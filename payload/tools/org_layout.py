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
