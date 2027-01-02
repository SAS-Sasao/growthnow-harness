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
    return next((i for i, (_, pat) in enumerate(LEVELS) if re.search(pat, str(role or ""))), len(LEVELS) - 1)   # 役割が空なら担当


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
_TEAM_TAIL = re.compile(r"チーム(?=$|・|（)")   # 組の名前の結び（語の中の「チーム」は残す）
ORG_MAX_NAMES = 6                            # HTML の担当の 1 つの箱に並べる行（名前か、役割と人数）の上限。スライドは 1 枚に入る数まで
NO_ROLE = "役割は未確認"


def role_of(p: dict) -> str:
    """人の役割の呼び名（label が先）。どちらも空なら「役割は未確認」。"""
    return str(p.get("label") or p.get("role") or "").strip() or NO_ROLE


def part_of(p: dict, people: list[dict]) -> str:
    """内数の行（原本の part_of）の、元の行の ID。元の行が people にいなければ空（その集まりでは内数にならない）。"""
    of = str(p.get("part_of") or "").strip()
    return of if of and of != p.get("id") and any(x.get("id") == of for x in people) else ""


def count_of(p: dict) -> int | str | None:
    """人数（count）。数字だけの文字は数に読む。「約 80」のような文字は文字のまま返す（無ければ None）。"""
    c = p.get("count")
    if isinstance(c, int) and not isinstance(c, bool):
        return c
    s = str(c or "").strip() if not isinstance(c, bool) else ""
    return int(s) if s.isdecimal() else s or None


def count_text(p: dict, gap: str = " ") -> str:
    """人数の出し方（「80 人」「約 80 人」）。人数が無ければ空。gap: 数と「人」の間。"""
    n = count_of(p)
    if n is None:
        return ""
    if re.match(r"(?i)TBD|未定|未確認", str(n)):   # 「TBD 人」「未確認 人」と出さない
        return "人数未定"
    said = not re.search(r"\d", str(n)) or str(n).endswith("人")   # 「若干名」のように、数の無い言い方はそのまま
    return str(n) if said else f"{n}{gap}人"


def heads(people: list[dict]) -> int:
    """人数。count のある行はその数、無い行は 1 人。元の行も people にいる内数の行は、二重に数えない。"""
    return sum(n if isinstance(n, int) else 1 for p in people if not part_of(p, people) for n in [count_of(p)]) or len(people)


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
    return _TEAM_TAIL.sub("", label.removeprefix(f"{side}の")).strip() or label


def _ids(who) -> list:
    ids = [w for w in (who if isinstance(who, list) else [who]) if w]
    return [] if ids == ["TBD"] else ids


def org_chart(people: list[dict], team: list[dict] | None, meetings=(), rules: dict | None = None) -> dict:
    """体制図の中身（座標を持たない）。組は人の所属（side）で枠に分ける。社外の側は人ごとの箱。

    返す: sides [(側, [決める人の箱, 窓口と PM の箱, 担当の箱])]、ext [(側, [箱])]、others {社外の側: 組に入らない人}、
    outside {発注元か開発側: 組に入っていない人}、unsided [(役割, 人)]、unassigned [役割]、roles（担当の決まった役割の数）、tbd、
    boss（役員どうしが出る会議の名前か None）、boss_ids（その会議に出る人の箱のうち、内側の 2 つ）、
    mids {側: (箱の id, 窓口か PM か)}、pm（PM の箱の id）。箱: id・title・role・side・people・level・ext・exec・tbd・same_as。"""
    idx = {p["id"]: p for p in people if isinstance(p, dict) and p.get("id")}
    patterns = list((rules or ORG_RULES).values())
    if not team:   # PJ 計画の体制が無いときは 1 人（1 行）を 1 組にする
        team = [{"role": role_of(p), "who": i} for i, p in idx.items()]
    sides: dict[str, list] = {}
    ext: dict[str, list] = {}
    unassigned, unsided, roles, tbd_n, boxed = [], [], 0, 0, set()

    def person_box(p, side, nid):
        return {"id": nid, "title": role_of(p), "role": str(p.get("role") or ""), "side": side,
                "people": [p], "level": 2, "ext": True, "tbd": dept_of(p) == "" and str(p.get("dept")) == "TBD"}

    for i, t in enumerate(team):
        ids = _ids(t.get("who"))
        duty_role = str(t.get("role") or "").strip()
        if not ids:
            unassigned.append(duty_role or NO_ROLE)
            continue
        label = str(t.get("label") or duty_role or NO_ROLE)
        ps = [idx[x] for x in ids if x in idx]
        no_side = [p for p in ps if side_of(p) == UNSIDED]
        if no_side or not ps:
            unsided.append((label, no_side))
        roles += 1
        duty_tbd = "TBD" in str(t.get("duty", ""))
        tbd_n += duty_tbd or any(str(p.get("dept", "")) == "TBD" for p in ps if side_of(p) != UNSIDED)
        for k, side in enumerate(dict.fromkeys(side_of(p) for p in ps if side_of(p) != UNSIDED)):
            sub = [p for p in ps if side_of(p) == side]
            if side in EXT_SIDES:
                for p in sub:
                    if p["id"] not in boxed:
                        ext.setdefault(side, []).append(person_box(p, side, f"ext{p['id']}"))
                        boxed.add(p["id"])
                continue
            lv = next((j for j, pat in enumerate(patterns) if re.search(pat, duty_role)), len(patterns) - 1)
            if all(level_of(p) == 0 for p in sub):
                lv = 0
            sides.setdefault(side, [[], [], []])[lv].append(
                {"id": f"team{i}" + (f"_{k}" if k else ""), "title": _team_title(label, side, lv), "role": label,
                 "side": side, "people": sub, "level": lv, "ext": False, "tbd": duty_tbd or any(str(p.get("dept", "")) == "TBD" for p in sub)})
            boxed.update(p["id"] for p in sub)
    # 決める人と窓口・PM は、組に入っていなくても箱にする（開発側の役員は、担当の組にいても役員の段にも出す）
    unsided_ids = {p["id"] for _, ps in unsided for p in ps}
    dev = INNER_SIDES[1]
    seen = {p["id"] for b in sides.get(dev, [[]])[0] for p in b["people"]}
    for p in idx.values():
        side, lv = side_of(p), level_of(p)
        exec_ = side == dev and lv == 0 and p["id"] not in seen
        if exec_ or (side in INNER_SIDES and lv < 2 and p["id"] not in boxed):
            sides.setdefault(side, [[], [], []])[lv].append(
                {"id": f"exec{p['id']}", "title": role_of(p), "role": str(p.get("role") or ""), "side": side,
                 "people": [p], "level": lv, "ext": False, "exec": side == dev and lv == 0, "tbd": False})
            boxed.add(p["id"])
    # 社外の側に、組に入る人が 1 人もいなければ全員を箱にする（参画者の表にいる側の枠は出す）
    others: dict[str, list] = {}
    for side in EXT_SIDES:
        rest = [p for p in idx.values() if side_of(p) == side and p["id"] not in boxed]
        if rest and side not in ext:
            ext[side] = [person_box(p, side, f"ext{p['id']}") for p in rest]
        elif rest:
            others[side] = rest
    # 社外でない側（知らない側・所属の無い人も）で組に入っていない人は、箱を作らずに役割の数と表で出す
    rest_of = [p for p in idx.values() if side_of(p) not in EXT_SIDES and p["id"] not in boxed | unsided_ids]
    outside = {side: [p for p in rest_of if side_of(p) == side] for side in dict.fromkeys(map(side_of, rest_of))}
    order = [s for s in SIDES if s in sides] + [s for s in sides if s not in SIDES]
    out = {"sides": [(s, sides[s]) for s in order], "ext": [(s, ext[s]) for s in EXT_SIDES if s in ext], "others": others, "outside": outside,
           "unsided": unsided, "unassigned": unassigned, "roles": roles, "tbd": tbd_n, "boss": None, "boss_ids": None, "mids": {},
           "pm": frozenset()}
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
    # 役員どうし: 両側の決める人が同じ会議に出るときだけ、会議の名前でつなぐ。線と「出る」の文は出席者の箱だけ
    lv0 = [dict(out["sides"]).get(s, [[]])[0] for s in INNER_SIDES]
    found = []
    for m in meetings or ():
        if not isinstance(m, dict) or not m.get("name"):
            continue
        who = {str(a) for a in (m.get("attendees") or [])}
        att = [[b for b in row if who & {p["id"] for p in b["people"]}] for row in lv0]
        if all(att):
            found.append((str(m["name"]), att))
    if found:
        out["boss"], att = next((f for f in found if "ステアリング" in f[0]), found[0])
        for b in att[1]:
            b["meeting"] = out["boss"]
        ids = [{b["id"] for b in row} for row in att]
        lv0[0].sort(key=lambda b: b["id"] in ids[0])      # 出る人を内側に（線がほかの箱を通らない）
        lv0[1].sort(key=lambda b: b["id"] not in ids[1])
        out["boss_ids"] = ([b["id"] for b in lv0[0] if b["id"] in ids[0]][-1], next(b["id"] for b in lv0[1] if b["id"] in ids[1]))
    return out


def org_fold(chart: dict, team_cap: int | None = None, ext_cap: int | None = None, upper: dict | None = None,
             where: str = "次の枚") -> dict:
    """1 枚に入らないときの形（元の chart は変えない）。どの段も入る分だけ箱を出し、残りは「ほか N（組・人）（次の枚）」にまとめる。
    team_cap: 担当の段の箱の数。ext_cap: 社外の枠の箱の数。upper: {(側の番号, 段): 箱の数} 上の 2 段（1 行に保つ）。
    上の 2 段は、問合せの線と会議の線の端の箱を先に残し、まとめた箱は枠の外側の端に置く。箱が 1 つしか並べられないときは、
    残した箱に「ほか N 人」を書き足す（名前を全部は消さない）。N は、組ならまとめた組の数、ほかは人数。中身は表。"""
    def more_box(rest, bid, unit, level, ext=False):
        n = len(rest) if unit == "組" else heads([p for b in rest for p in b["people"]])
        return {"id": bid, "title": f"ほか {n} {unit}（{where}）", "role": "", "side": rest[0]["side"], "people": [],
                "folded": [p for b in rest for p in b["people"]],
                "level": level, "ext": ext, "more": n, "tbd": any(b["tbd"] for b in rest)}

    def fold(boxes, cap, bid, unit, level, ext=False):
        if cap is None or len(boxes) <= max(cap, 1):
            return boxes
        keep, rest = boxes[:max(cap, 1) - 1], boxes[max(cap, 1) - 1:]
        return keep + [more_box(rest, bid, unit, level, ext)]

    def fold_upper(k, lv, side, row):
        cap = (upper or {}).get((k, lv))
        if cap is None or len(row) <= cap:
            return row
        first = [chart["mids"].get(side, (None,))[0], *(chart["boss_ids"] or ()), *chart["pm"]]
        order = sorted(row, key=lambda b: first.index(b["id"]) if b["id"] in first else len(first))
        kept = {b["id"] for b in order[:max(cap - 1, 1)]}
        keep, rest = [b for b in row if b["id"] in kept], [b for b in row if b["id"] not in kept]
        if cap < 2:
            gone = [p for b in rest for p in b["people"]]
            return [dict(keep[0], extra=heads(gone), folded=gone)]
        more = more_box(rest, f"upmore{k}_{lv}", "人", lv)
        return [more] + keep if k == 0 else keep + [more]

    return dict(chart,
                sides=[(side, [fold_upper(k, 0, side, levels[0]), fold_upper(k, 1, side, levels[1]),
                               fold(levels[2], team_cap, f"more{k}", "組", 2)]) for k, (side, levels) in enumerate(chart["sides"])],
                ext=[(side, fold(boxes, ext_cap, f"extmore{k}", "人", 2, True)) for k, (side, boxes) in enumerate(chart["ext"])])


def org_box_text(box: dict, mode: str = "names", compact: bool = False, name_cap: int | None = None, where: str = "次の枚",
                 line_cap: int = ORG_MAX_NAMES) -> list[tuple]:
    """箱の中の行 [(種類, 中身)]。種類は name（人の名前。主）・title（組の名前。主）・sub（小さい行）・role（役割と人数。箱の幅で折ってよい）・
    last（(役割と人数, 1 行に入らないときの文) の組）。何人（何行）もいる担当の組は、どの mode でも _member_lines の形で出す。
    mode: names（分かる名前を出す）・count・top（1 人の担当の組も人数）。決める人・窓口と PM・社外の名前はどの mode でも出す。
    compact: 社外の箱の部署を次の枚の表へ送る。name_cap: 上の 2 段の 1 つの箱に並べる名前の数の上限（残りは「ほか N 人」）。
    line_cap: 担当の 1 つの箱に並べる行の数の上限。
    部署の細目と出し切れない名前は表。"""
    extra = box.get("extra", 0)
    lines = _box_lines(box, mode, compact, name_cap, where, extra, line_cap)
    if extra and not any(v.startswith("ほか ") for k, v in lines if k == "sub"):
        lines = lines + [("sub", f"ほか {extra} 人（{where}）")]
    return lines


def is_group_box(box: dict) -> bool:
    """だれが入るかを 1 行ずつ出す箱か（何人〈何行〉もいる担当の組。前の箱の人がそのまま受け持つ組と、社外・まとめた箱を除く）。"""
    return box["level"] == 2 and len(box["people"]) > 1 and not (box.get("same_as") or box.get("ext") or box.get("more"))


def _member_lines(box: dict, cap: int) -> list[tuple]:
    """何人（何行）もいる担当の組の箱: だれが入るかを 1 行ずつ。全員の名前が決まっていれば名前、まだなら役割と人数、
    混ざるときは行ごとに「役割 名前」か「役割 人数」。行を足した人数は出さない（別の行の内数の行があり、足すと二重になる）。
    cap を越える分は「ほか N 人」「ほか N 役割」。残りが 1 つなら、「ほか 1」と同じ 1 行でそのまま出す。内数の行は、元の行のすぐ下に「うち」を付けて並べる。"""
    import kickoff
    ps, title = box["people"], box["title"]
    if all(map(kickoff.has_name, ps)):
        shown = ps[:cap + (len(ps) - cap == 1)]
        rest = ps[len(shown):]
        more = heads(rest) - sum(bool(part_of(p, rest + [p])) for p in shown) if rest else 0   # 名前を出した内数の人は、残りの元の行の人数から引く
        return [("name", str(p["name"]).strip()) for p in shown] + ([("sub", f"ほか {more} 人")] if more > 0 else []) + [("sub", title)]
    order: list[dict] = []

    def put(p):
        if p not in order:
            order.append(p)
            for q in ps:
                if part_of(q, ps) == p["id"]:
                    put(q)
    for p in [p for p in ps if not part_of(p, ps)] + ps:   # 後ろの ps は、内数どうしが指し合う行も落とさないため
        put(p)

    def line(p):   # 名字と名前・数と「人」の間は離さない空き
        who = re.sub(r"\s+", "\u00a0", str(p["name"]).strip()) if kickoff.has_name(p) else count_text(p, "\u00a0")
        return ("うち" if part_of(p, ps) else "") + short_member(p) + (f" {who}" if who else "")
    rest = order[cap:]
    roles = {short_member(p) for p in rest}   # 同じ役割の人が何行いても 1 つに数える
    only = roles <= {short_member(p) for p in order[:cap]} and all(map(kickoff.has_name, rest))   # 残りが、もう出した役割の人だけ
    more = f"ほか {len(rest)} 人" if only else f"ほか {len(roles)} 役割"
    tail = [("last", (line(rest[0]), more))] if len(rest) == 1 else [("sub", more)] if rest else []
    return [("title", title)] + [("role", line(p)) for p in order[:cap]] + tail


def _box_lines(box: dict, mode: str, compact: bool, name_cap: int | None, where: str, extra: int, line_cap: int) -> list[tuple]:
    import kickoff
    title = box["title"]
    if box.get("more"):
        return [("title", title)]
    ps, lv = box["people"], box["level"]
    named = [p for p in ps if kickoff.has_name(p)]
    name = lambda p: str(p.get("name")).strip()
    counted = all(count_of(p) is not None for p in ps)
    if box.get("ext"):
        p = ps[0]
        dept = dept_of(p)
        m = _DEPT_NOTE.match(dept)
        if m and m.group(2).endswith(m.group(1)):
            dept = m.group(2)
        if "会社" in dept:
            title = title.removesuffix("の会社")
        if compact:
            dept = ""
        cnt = count_text(p)
        if named:
            return [("name", name(p))] + [("sub", v) for v in (title, dept, cnt) if v]
        return [("title", title)] + [("sub", v) for v in (dept, cnt or "名前は未確認") if v]
    if is_group_box(box):
        return _member_lines(box, line_cap)
    if named and (lv < 2 or (mode == "names" and len(named) <= ORG_MAX_NAMES) or (mode == "count" and len(ps) == 1)):
        shown = named[:name_cap] if lv < 2 and name_cap else named
        rest = [p for p in ps if p not in shown]
        more = (heads(rest) if rest else 0) + extra
        return [("name", name(p)) for p in shown] + ([("sub", f"ほか {more} 人（{where}）")] if more else []) + [("sub", title)]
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
    return head + [("sub", f"{heads(ps)} 人")]


def org_detail_rows(chart: dict) -> list[list[str]]:
    """組ごとの名前と部署の表の行（側・組・名前か人数・部署・役割）。役割が部署と同じ文字なら「—」。"""
    import kickoff
    rows = []

    def one(side, team, p):
        who = str(p.get("name")).strip() if kickoff.has_name(p) else count_text(p) or "名前は未確認"
        role = role_of(p)
        dept = dept_of(p)
        rows.append([side, team, who, dept or "—", role if role != dept else "—"])

    for side, levels in chart["sides"]:
        for b in (b for row in levels for b in row):
            for p in b["people"]:
                one(side, b["role"], p)
    for side, boxes in chart["ext"]:
        for b in boxes:
            one(side, b["title"], b["people"][0])
    for side, ps in list(chart["outside"].items()) + list(chart["others"].items()):
        for p in ps:
            one(side, "（組の外）", p)
    return rows
