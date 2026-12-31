"""体制図の並べ方（座標を持たない）。ステークホルダーの関係図・エスカレーションの図・体制図が同じ並べ方を使う。

オーナー指摘 100（2026-12-20）: 関係図の線がごちゃごちゃで分かりづらい。体制図をベースにする。
並べ方は 2 つの決まりだけ:
- 側（区画）: 発注元・開発側・発注元の取引先・関係する外部。参画者の表の side だけで決める（部署の文字の会社名などから推さない。
  無ければ「所属が未記入」の群に置き、検査 PK7 が知らせる。独立レビュー T2、2026-12-25）。
- 段: 決める人 → 窓口と PM → 担当（上から）。原本の level が無ければ役割から推す（tier_of。エスカレーションの図の pj_manage.esc_tier と同じ決まり）。
名前は体制図・関係図・エスカレーションの図でそろえる（INNER_SIDES・LEVEL_NAMES。2026-12-20 night-pjplan と合わせた）。
組織の内側の上下は線でなく段の配置で示す。座標は描く側（diagrams.py の SVG・render_slides.py の図形）が、それぞれの単位で決める。
"""
from __future__ import annotations

import re

INNER_SIDES = ("発注元", "開発側")                  # 2 つの側（体制図の区画）
EXT_SIDES = ("発注元の取引先", "関係する外部")        # 2 つの側の外の帯
SIDES = INNER_SIDES + EXT_SIDES
UNSIDED = "所属が未記入"                         # side の無い人の群（推さない。図の最後に置く）
LEVEL_NAMES = ("決める人", "窓口と PM", "担当")       # 段の名前（上から。pj_manage.ESC_TIERS・r_org と同じ語）
LEVELS = tuple(zip(LEVEL_NAMES, (r"経営|決裁|役員|ステアリング", r"窓口|PM", r".")))
_LEVEL_ALIASES = {"決裁": 0, "窓口・PM": 1, "実務": 2}   # 前の名前でも受ける


def tier_of(role: str) -> int:
    """役割の文字から段の番号（0 = 決める人・1 = 窓口と PM・2 = 担当）。"""
    return next(i for i, (_, pat) in enumerate(LEVELS) if re.search(pat, str(role or "")))


def side_or_guess(sh: dict) -> str:
    """人の側。所属（side）があれば所属、無ければ 0.9.0 の前と同じ見分け（部署と役割）で推す。
    レビュー記録表・見積の人の割当など、工数を顧客側と開発側に分けて数える所だけが使う（前からの案件の数を変えない）。
    体制図・関係図は推さない（side_of）。所属の無い人の知らせ（PK7.所属）の「案」にも使う。"""
    s = sh.get("side")
    if s:
        return str(s)
    dept, role = str(sh.get("dept", "")), str(sh.get("role", ""))
    if "GrowthNow" in dept or role.startswith("開発側"):
        return "開発側"
    if re.search(r"医療機関|病院|顧客の顧客", dept):
        return "発注元の取引先"
    if re.search(r"システムの持ち主|別の案件|保守の担当|保守の会社", role) or re.search(r"外部の会社", dept):
        return "関係する外部"
    return "発注元"


def side_of(sh: dict) -> str:
    """人の側。参画者の表の side だけ（diagrams.side_of もここを使う）。無ければ推さずに UNSIDED。"""
    s = str(sh.get("side") or "").strip() if isinstance(sh, dict) else ""
    return s or UNSIDED


def level_of(sh: dict) -> int:
    """段の番号（0 = 決める人・1 = 窓口と PM・2 = 担当）。原本の level（段の名前か番号）が先。無ければ役割から推す。"""
    lv = sh.get("level")
    names = [n for n, _ in LEVELS]
    if isinstance(lv, int) and 0 <= lv < len(LEVELS):
        return lv
    if isinstance(lv, str) and lv in names:
        return names.index(lv)
    if isinstance(lv, str) and lv in _LEVEL_ALIASES:
        return _LEVEL_ALIASES[lv]
    return tier_of(sh.get("role", ""))


def org_model(people: list[dict]) -> list[dict]:
    """人（stakeholders の items か、それと同じ形の行）を側と段に分ける。
    返す: [{"side": 側の名前, "ext": 社外か, "levels": [[人の行, …] 決める人, [...] 窓口と PM, [...] 担当]}]（人のいない側は返さない）。
    側の順は SIDES（知らない側は後ろ）。段の中は原本の順。"""
    groups: dict[str, list[list[dict]]] = {}
    for p in people:
        if not isinstance(p, dict) or not p.get("id"):
            continue
        groups.setdefault(side_of(p), [[] for _ in LEVELS])[level_of(p)].append(p)
    order = [s for s in SIDES if s in groups] + [s for s in groups if s not in SIDES and s != UNSIDED] + [s for s in (UNSIDED,) if s in groups]
    return [{"side": s, "ext": s in EXT_SIDES, "levels": groups[s]} for s in order]


# ---------------------------------------------------------------- 体制図（1 枚の組織図）
ORG_RULES = {LEVEL_NAMES[0]: "決裁|経営", LEVEL_NAMES[1]: "PM|窓口", LEVEL_NAMES[2]: "."}   # 様式の levels が無いとき
_MEMBER_TAIL = re.compile(r"(のシステムの持ち主|の持ち主|の部署|の担当)$")
_DEPT_NOTE = re.compile(r"^(.*?)（(.+)）$")


def heads(people: list[dict]) -> int:
    """人数。count のある行はその数、無い行は 1 人。"""
    return sum(p["count"] if isinstance(p.get("count"), int) else 1 for p in people) or len(people)


def dept_of(p: dict) -> str:
    d = str(p.get("dept") or "").strip()
    return "" if d == "TBD" else d


def short_member(p: dict) -> str:
    """組の箱に並べる短い呼び名（abbr か label から「の持ち主」などの結びを外す）。"""
    s = str(p.get("abbr") or p.get("label") or p.get("role") or "").strip()
    return _MEMBER_TAIL.sub("", s) or s


def _team_title(label: str, side: str, level: int) -> str:
    """担当の組の名前は、枠で分かる「開発側の」と「チーム」を外す。"""
    if level < 2:
        return label
    return label.removeprefix(f"{side}の").replace("チーム", "") or label


def _ids(who) -> list:
    ids = [w for w in (who if isinstance(who, list) else [who]) if w]
    return [] if ids == ["TBD"] else ids


def org_chart(people: list[dict], team: list[dict] | None, meetings=(), rules: dict | None = None) -> dict:
    """体制図の中身（座標を持たない）。組は人の所属（side）で枠に分ける。社外の側は人ごとの箱。

    返す: sides [(側, [決める人の箱, 窓口と PM の箱, 担当の箱])]、ext [(側, [箱])]、others {社外の側: 組に入らない人}、
    unsided [(役割, 人)]、unassigned [役割]、roles（担当の決まった役割の数）、tbd、boss（役員どうしが出る会議の名前か None）、
    mids {側: (箱の id, 窓口か PM か)}、pm（PM の箱の id）。箱: id・title・role・side・people・level・ext・exec・tbd・same_as。"""
    idx = {p["id"]: p for p in people if isinstance(p, dict) and p.get("id")}
    patterns = list((rules or ORG_RULES).values())
    if not team:   # PJ 計画の体制が無いときは 1 人（1 行）を 1 組にする
        team = [{"role": str(p.get("label") or p.get("role") or ""), "who": i} for i, p in idx.items()]
    sides: dict[str, list] = {}
    ext: dict[str, list] = {}
    unassigned, unsided, roles, tbd_n, boxed = [], [], 0, 0, set()

    def person_box(p, side, nid):
        return {"id": nid, "title": str(p.get("label") or p.get("role") or ""), "role": str(p.get("role") or ""), "side": side,
                "people": [p], "level": 2, "ext": True, "tbd": dept_of(p) == "" and str(p.get("dept")) == "TBD"}

    for i, t in enumerate(team):
        ids = _ids(t.get("who"))
        if not ids:
            unassigned.append(t["role"])
            continue
        label = str(t.get("label") or t["role"])
        ps = [idx[x] for x in ids if x in idx]
        no_side = [p for p in ps if side_of(p) == UNSIDED]
        if no_side or not ps:
            unsided.append((label, no_side))
        roles += 1
        duty_tbd = "TBD" in str(t.get("duty", ""))
        tbd_n += duty_tbd or any(str(p.get("dept", "")) == "TBD" for p in ps if side_of(p) != UNSIDED)
        for side in dict.fromkeys(side_of(p) for p in ps if side_of(p) != UNSIDED):
            sub = [p for p in ps if side_of(p) == side]
            if side in EXT_SIDES:
                for p in sub:
                    if p["id"] not in boxed:
                        ext.setdefault(side, []).append(person_box(p, side, f"ext{p['id']}"))
                        boxed.add(p["id"])
                continue
            lv = next(j for j, pat in enumerate(patterns) if re.search(pat, t["role"]))
            if all(level_of(p) == 0 for p in sub):
                lv = 0
            sides.setdefault(side, [[], [], []])[lv].append(
                {"id": f"team{i}" + ("" if side in INNER_SIDES else f"_{len(sides)}"), "title": _team_title(label, side, lv), "role": label,
                 "side": side, "people": sub, "level": lv, "ext": False, "tbd": duty_tbd or any(str(p.get("dept", "")) == "TBD" for p in sub)})
            boxed.update(p["id"] for p in sub)
    # 開発側の役員: 参画者の表に 所属=開発側・段=決める人 の人がいるときだけ
    dev = INNER_SIDES[1]
    seen = {p["id"] for b in sides.get(dev, [[]])[0] for p in b["people"]}
    for p in idx.values():
        if side_of(p) == dev and level_of(p) == 0 and p["id"] not in seen:
            sides.setdefault(dev, [[], [], []])[0].append(
                {"id": f"exec{p['id']}", "title": str(p.get("label") or p.get("role") or ""), "role": str(p.get("role") or ""), "side": dev,
                 "people": [p], "level": 0, "ext": False, "exec": True, "tbd": False})
            boxed.add(p["id"])
    # 社外の側に、組に入る人が 1 人もいなければ全員を箱にする（参画者の表にいる側の枠は出す）
    others: dict[str, list] = {}
    for side in EXT_SIDES:
        rest = [p for p in idx.values() if side_of(p) == side and p["id"] not in boxed]
        if rest and side not in ext:
            ext[side] = [person_box(p, side, f"ext{p['id']}") for p in rest]
        elif rest:
            others[side] = rest
    order = [s for s in SIDES if s in sides] + [s for s in sides if s not in SIDES]
    out = {"sides": [(s, sides[s]) for s in order], "ext": [(s, ext[s]) for s in EXT_SIDES if s in ext], "others": others,
           "unsided": unsided, "unassigned": unassigned, "roles": roles, "tbd": tbd_n, "boss": None, "mids": {}, "pm": frozenset()}
    # 同じ側の同じ段で、人がすでに前の箱にいる組は「〜の N 人が担当」
    for _, levels in out["sides"]:
        for row in levels:
            for k, b in enumerate(row):
                mine = {p["id"] for p in b["people"]}
                b["same_as"] = next((a["title"] for a in row[:k] if mine <= {p["id"] for p in a["people"]}), None)
    # 窓口を内側に（問合せ・回答の線は窓口どうし。窓口の無い側だけ PM）
    pm = set()
    for n, (side, levels) in enumerate(out["sides"]):
        kind = {b["id"]: "窓口" if "窓口" in b["role"] else "PM" if "PM" in b["role"] else b["role"] for b in levels[1]}
        pm |= {k for k, v in kind.items() if v == "PM"}
        if levels[1]:
            levels[1].sort(key=lambda b: (kind[b["id"]] == "窓口") if n == 0 else (kind[b["id"]] != "窓口"))
            end = levels[1][-1 if n == 0 else 0]["id"]
            out["mids"][side] = (end, kind[end])
    out["pm"] = frozenset(pm)
    # 役員どうし: 両側の決める人が同じ会議に出るときだけ、会議の名前でつなぐ
    top = [{p["id"] for b in sides.get(s, [[]])[0] for p in b["people"]} for s in INNER_SIDES]
    names = [str(m.get("name")) for m in meetings or () if isinstance(m, dict) and m.get("name")
             and all(t & {str(a) for a in (m.get("attendees") or [])} for t in top)]
    has_exec = any(b.get("exec") or b["level"] == 0 for b in sides.get(dev, [[]])[0])
    if names and has_exec:
        out["boss"] = next((n for n in names if "ステアリング" in n), names[0])
        for b in sides[dev][0]:
            b["meeting"] = out["boss"]
    return out


def org_box_text(box: dict, mode: str = "names") -> list[tuple]:
    """箱の中の行 [(種類, 中身)]。種類は name（人の名前。主）・title（組の名前。主）・sub（小さい行）・members（短い呼び名の並び）。
    mode: names（分かる名前を全部）・count（何人もいる担当の組は人数）・top（担当の組はどれも人数。決める人・窓口と PM は名前）・
    tight（どの箱も組の名前と人数）。部署の細目と出し切れない名前は表。"""
    import kickoff
    ps, lv, title = box["people"], box["level"], box["title"]
    named = [p for p in ps if kickoff.has_name(p)]
    name = lambda p: str(p.get("name")).strip()
    counted = all(isinstance(p.get("count"), int) for p in ps)
    if box.get("ext"):
        p = ps[0]
        dept = dept_of(p)
        m = _DEPT_NOTE.match(dept)
        if m and m.group(2).endswith(m.group(1)):
            dept = m.group(2)
        if "会社" in dept:
            title = title.removesuffix("の会社")
        cnt = f"{p['count']} 人" if isinstance(p.get("count"), int) else ""
        if named and mode != "tight":
            return [("name", name(p))] + [("sub", v) for v in (title, dept, cnt) if v]
        return [("title", title)] + [("sub", v) for v in (dept, cnt or "名前は未確認") if v]
    if named and mode != "tight" and (mode == "names" or lv < 2 or (mode == "count" and len(ps) == 1)):
        rest = [p for p in ps if not kickoff.has_name(p)]
        return [("name", name(p)) for p in named] + ([("sub", f"ほか {heads(rest)} 人")] if rest else []) + [("sub", title)]
    head = [("title", title)]
    if box.get("exec"):   # 開発側の役員は、顧客の決める人と同じ会議に出るときは会議の名前、ほかは人数
        return head + [("sub", f"{box['meeting']}に出る" if box.get("meeting") else f"{heads(ps)} 人")]
    if box.get("same_as"):
        return head + [("sub", f"{box['same_as']}の"), ("sub", f"{heads(ps)} 人が担当")]
    depts = "・".join(dict.fromkeys(d for d in map(dept_of, ps) if d))
    if len(ps) == 1 and not counted and not named:
        return head + [("sub", "・".join(v for v in ("名前は未確認", depts if lv == 0 else "") if v))]
    if lv == 0:
        return head + [("sub", f"{depts}（{heads(ps)} 人）" if depts else f"{heads(ps)} 人")]
    if lv == 2 and len(ps) > 1 and mode == "names" and not named:
        return head + [("members", [short_member(p) for p in ps])]
    return head + [("sub", f"{heads(ps)} 人")]


def org_detail_rows(chart: dict) -> list[list[str]]:
    """組ごとの名前と部署の表の行（側・組・名前か人数・部署・役割）。役割が部署と同じ文字なら「—」。"""
    import kickoff
    rows = []

    def one(side, team, p):
        who = str(p.get("name")).strip() if kickoff.has_name(p) else f"{p['count']} 人" if isinstance(p.get("count"), int) else "名前は未確認"
        role = str(p.get("label") or p.get("role") or "")
        dept = dept_of(p)
        rows.append([side, team, who, dept or "—", role if role and role != dept else "—"])

    for side, levels in chart["sides"]:
        for b in (b for row in levels for b in row):
            for p in b["people"]:
                one(side, b["role"], p)
    for side, boxes in chart["ext"]:
        for b in boxes:
            one(side, b["title"], b["people"][0])
    for side, ps in chart["others"].items():
        for p in ps:
            one(side, "（組の外）", p)
    return rows
