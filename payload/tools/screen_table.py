"""screen_table — 想定の画面を「画面と使う人」の表と「機能要件と画面の対応」の表にする組み立て（スライドと HTML で共通）。

画面数の表・使う人 → 画面 → 機能の図・画面の一覧は、画面が多いと枚が増え、短い時間で全体をつかめない。
行が画面・列が使う人の表にまとめ、種類・行き先・機能の細目は画面一覧（DOC-D13）に任せる。画面を持たない機能要件も対応の表に出す。

原本（functional-requirements.yaml）の任意の欄。どれも無くても表は作れる。
  screens[].summary   表の「できること」の 1 行。無ければ purpose の最初の文（括弧書きを外す）、それも無ければ載る機能の名前
  screens[].group     表の「業務」の欄の組の名前。無ければ screens[].bp の最初の業務の名前
  items[].no_screen   画面を持たない機能要件の、画面の代わりの種類（例: 処理のみ）。無ければ、種類（kind）が 外部IF・データ・帳票の
                      行はその言葉を、ほか（機能）は「未記入」を出す（推して言い切らない）
TBD・未定と書いた欄は、表に TBD のまま出さない。任意の欄と呼び名（summary・group・no_screen・abbr・label など）は書いていないのと同じに扱い、
代わりの無い欄（画面と機能要件の名前・できること・機能要件の番号・端末）は「未定」と出す。
表の列の見出しの人の呼び名は、参画者の表の abbr（略した呼び名）→ label → role。括弧書きは、ほかの人と同じ名前にならなければ外す。
"""
from __future__ import annotations

import re

import inquiries as INQ
import org_layout

COMMON_TYPES = ("ログイン・認証", "メニュー")             # この種類の画面は、使う人の数によらず共通の表に出す
COMMON_ORDER = ("ログイン・認証", "設定", "メニュー", "通知")  # 共通の表の行の順（ほかの種類は後ろ）
COMMON_MIN_USERS = 3                                     # 「使う人の全員」で共通と見なすのは、使う人がこの数以上のとき
NO_SCREEN_WORDS = {"外部IF": "外部 IF", "データ": "データ", "帳票": "帳票"}   # 種類そのものが根拠になる物だけ
UNFILLED = "未記入"                                       # 画面も、画面の代わりの種類も原本に無い
EXTERNAL_DEFAULT = "社外"


def _list(v) -> list:
    if v in (None, "", []):
        return []
    return v if isinstance(v, list) else [x.strip() for x in re.split(r"[・、,]", str(v)) if x.strip()]


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def live(rows) -> list[dict]:
    return [r for r in rows or [] if isinstance(r, dict) and _s(r.get("status")) != "削除"]


def bare(name: str) -> str:
    """名前の括弧書きを外す（入れ子は内側から繰り返す）。"""
    out = name
    while True:
        cut = re.sub(r"\s*[（(][^（）()]*[）)]", "", out)
        if cut == out:
            return out.strip() or name
        out = cut


def is_tbd(u: str) -> bool:
    return u.startswith("TBD") or u in ("未定", "使う人 未定")


def filled(v) -> str:
    """書いてある値。TBD・未定は、書いていないのと同じ（空）。"""
    s = _s(v)
    return "" if is_tbd(s) else s


def tbd_word(s: str) -> str:
    """表に出す語。TBD は「未定」。"""
    return "未定" if is_tbd(s) else s


def needs_reason(kind: str) -> bool:
    """画面が無ければ理由の欄（no_screen）を書く種類。種類そのものが根拠になる 外部IF・データ のほかは全部（表の「未記入」と数を合わせる）。"""
    return kind == "帳票" or kind not in NO_SCREEN_WORDS


def device_column(scs: list[dict]) -> bool:
    """社内の画面の表に端末の列を出すか。"""
    return len({tuple(sc["devices"]) for sc in scs}) > 1 or any(sc["tbd_device"] for sc in scs)


def _people(stakeholders: list[dict], used: list[str]) -> dict[str, dict]:
    """画面の使う人。参画者の表の順で、同じ部署の人は最初の人の所にまとめる（列を読みやすくする）。表に無い値はそのまま名前にする。"""
    sh = {_s(x.get("id")): x for x in stakeholders or [] if isinstance(x, dict) and x.get("id")}
    order: dict = {}
    for i, (uid, x) in enumerate(sh.items()):
        dept = _s(x.get("dept")) if not isinstance(x.get("dept"), list) else "・".join(map(str, x["dept"]))
        side = org_layout.side_or_guess(x)   # 社外の人は組織がばらばらなので、表の順のまま
        order.setdefault((side, dept if dept and dept != "TBD" and side in org_layout.INNER_SIDES else uid), []).append(uid)
    ranked = [u for group in order.values() for u in group]
    ids = sorted(used, key=lambda u: (ranked.index(u) if u in ranked else len(ranked), used.index(u)))
    out: dict[str, dict] = {}
    for u in ids:
        x = sh.get(u)
        full = (filled(x.get("label")) or filled(x.get("role")) or u) if x else u
        short = filled(x.get("abbr")) if x else ""
        out[u] = {"name": full, "head": short or bare(full), "ext": bool(x) and org_layout.side_or_guess(x) in org_layout.EXT_SIDES,
                  "org": bare(filled(x.get("org")) or filled(x.get("dept"))) if x else ""}
    heads = [v["head"] for v in out.values()]
    for v in out.values():   # 括弧書きを外すと同じ名前になる人は、外さない
        if heads.count(v["head"]) > 1:
            v["head"] = v["name"]
    return out


def _does(sc: dict, fn_names: dict[str, str], fns: list[str]) -> str:
    if _s(sc.get("summary")):
        return tbd_word(_s(sc["summary"]))
    first = bare(_s(sc.get("purpose")).split("。")[0]).strip()
    if first:
        return tbd_word(first)
    return "、".join(bare(fn_names.get(f, f)) for f in fns) or "—"


def _screen_fns(sc: dict, known) -> list[str]:
    """画面に載る機能要件の ID（重なりを除く）。TBD の値も返す。"""
    ids = [_s(f.get("id") or f.get("name")) if isinstance(f, dict) else _s(f)
           for f in _list(sc.get("functions") or sc.get("features")) + [x for x in _list(sc.get("fn")) if _s(x) in known or is_tbd(_s(x))]]
    return list(dict.fromkeys(i for i in ids if i))


def build(doc: dict, stakeholders: list[dict], processes: list[dict], whole: dict | None = None, inquiries: list | None = None) -> dict:
    """返す: {screens, users, internal, external, ext_label, fns, on_screen, split, unfilled}。画面が無ければ screens は空。

    whole: 分けた版（サブシステムごと）の、絞る前の原本。機能要件と画面の対応はここから引き、この版に無い画面は elsewhere に入れる。
    inquiries: 問合せの行。画面の inquiry のうち、客先向けに出せるもの（内部の問合せでない行）だけを注に添える。"""
    doc = doc or {}
    whole = whole or doc
    items = live(doc.get("items"))
    fns = {_s(x.get("id")): x for x in items if x.get("id")}
    every = {_s(x.get("id")): x for x in whole.get("items") or [] if isinstance(x, dict) and x.get("id")}
    gone = {i for i, x in every.items() if _s(x.get("status")) == "削除"}
    fn_names = {i: tbd_word(_s(x.get("name") or x.get("label") or i)) for i, x in every.items()}
    shown = None if inquiries is None else {_s(q.get("id")) for q in inquiries if isinstance(q, dict) and not INQ.is_internal(q)}
    procs = {_s(p.get("id")): (k, tbd_word(bare(_s(p.get("name"))))) for k, p in enumerate(processes or []) if isinstance(p, dict)}
    screens = []
    for sc in live(doc.get("screens")):
        users = []
        for u in _list(sc.get("users") or sc.get("roles") or sc.get("actor") or sc.get("by") or sc.get("who") or sc.get("user")):
            u = _s(u.get("id") or u.get("name")) if isinstance(u, dict) else _s(u)
            if u and not is_tbd(u) and u not in users:
                users.append(u)
        raw = sc.get("users") or sc.get("roles") or sc.get("actor") or sc.get("by") or sc.get("who") or sc.get("user")
        partial = bool(users) and any(is_tbd(_s(u.get("id") or u.get("name")) if isinstance(u, dict) else _s(u)) for u in _list(raw))
        listed = _screen_fns(sc, every)
        ids = [i for i in listed if i not in gone and not is_tbd(i)]
        devices = [_s(d) for d in _list(sc.get("device") or sc.get("devices") or sc.get("terminal"))]
        asked = [q for q in (_s(x) for x in _list(sc.get("inquiry"))) if q and q != "TBD" and (shown is None or q in shown)]
        bps = [_s(b) for b in _list(sc.get("bp"))]
        bp = next((b for b in bps if b in procs), None)
        screens.append({"id": _s(sc.get("id")), "name": tbd_word(_s(sc.get("label") or sc.get("name") or sc.get("id"))),
                        "type": _s(sc.get("type") or sc.get("kind")), "users": users, "fns": ids, "tbd_fns": any(map(is_tbd, listed)),
                        "devices": devices, "tbd_users": partial, "tbd_device": any(is_tbd(d) for d in devices), "inquiry": asked,
                        "does": _does(sc, fn_names, ids), "group": filled(sc.get("group")) or (procs[bp][1] if bp else "その他"),
                        "order": procs[bp][0] if bp else len(procs)})
    used = list(dict.fromkeys(u for sc in screens for u in sc["users"]))
    people = _people(stakeholders, used)
    for sc in screens:
        sc["users"] = [u for u in people if u in sc["users"]]
        common = sc["type"] in COMMON_TYPES or (len(people) >= COMMON_MIN_USERS and len(sc["users"]) == len(people))
        sc["side"] = "common" if common else ("external" if sc["users"] and all(people[u]["ext"] for u in sc["users"]) else "internal")
    column = device_column([sc for sc in screens if sc["side"] == "internal"])
    for sc in screens:   # 端末の欄が空の画面も、升に「未定」と出る表では注の件数に数える
        sc["open_device"] = sc["tbd_device"] or (not sc["devices"] and (sc["side"] != "internal" or column))
    orgs = {v["org"] for v in people.values() if v["ext"]}
    ext_label = orgs.pop() if len(orgs) == 1 and next(iter(orgs)) else EXTERNAL_DEFAULT
    on: dict[str, list[str]] = {}
    for sc in screens:
        for f in sc["fns"]:
            on.setdefault(f, []).append(sc["id"])
    here = {sc["id"] for sc in screens}
    away: dict[str, list[str]] = {}   # 分けた版: 別の版の画面
    for sc in live(whole.get("screens")):
        if _s(sc.get("id")) not in here:
            for f in _screen_fns(sc, every):
                away.setdefault(f, []).append(_s(sc.get("id")))
    split = bool({_s(s.get("id")) for s in live(whole.get("screens"))} - here
                 or {_s(x.get("id")) for x in live(whole.get("items")) if x.get("id")} - set(fns))
    rows = []
    for i, x in fns.items():
        reason = filled(x.get("no_screen")) or NO_SCREEN_WORDS.get(_s(x.get("kind")), UNFILLED)
        rows.append({"id": i, "name": bare(fn_names[i]), "screens": on.get(i, []), "elsewhere": away.get(i, []), "reason": reason})
    return {"screens": screens, "users": people, "ext_label": ext_label, "fns": rows, "on_screen": sum(1 for r in rows if r["screens"]),
            "split": split, "unfilled": sum(1 for r in rows if not r["screens"] and not r["elsewhere"] and r["reason"] == UNFILLED),
            "internal": [u for u, v in people.items() if not v["ext"]], "external": [u for u, v in people.items() if v["ext"]]}


def map_title(m: dict) -> str:
    """対応の表の題。分けた版は、数えた画面がこの版の物であることを言う。"""
    return f"機能要件 {len(m['fns'])} 件と画面の対応: {m['on_screen']} 件が{'この版の' if m['split'] else ''}画面に載る"


def map_note(m: dict) -> str:
    """対応の表の注（灰色の意味と、未記入の件数）。灰色の行が無ければ空。"""
    if not any(not r["screens"] and not r["elsewhere"] for r in m["fns"]):
        return ""
    if m["unfilled"]:
        return f"灰色は画面に結び付いていない機能要件。右の列は、画面の代わりの種類。画面との対応が未記入: {m['unfilled']} 件"
    return "灰色は画面を持たない機能要件。右の列は、画面の代わりの種類"


def screen_name(sc: dict) -> str:
    """表に出す画面の名前。使う人の一部が未定の画面には印を付ける（全員が未定の画面は、○ が無いことで分かる）。"""
    return sc["name"] + ("（未定あり）" if sc["tbd_users"] else "")


def _asked(rows: list[dict]) -> str:
    ids = list(dict.fromkeys(q for sc in rows for q in sc["inquiry"]))
    if not ids:
        return ""
    return f"（問合せ {'、'.join(ids[:3])}{f' ほか {len(ids) - 3}' if len(ids) > 3 else ''}）"


def open_notes(scs: list[dict]) -> list[str]:
    """この表の画面で決まっていないことの注。件数と、原本にある問合せの番号。"""
    out = []
    users = [sc for sc in scs if sc["tbd_users"]]
    if users:
        out.append(f"（未定あり）の画面は、使う人の一部が未定: {len(users)} 画面{_asked(users)}")
    devices = [sc for sc in scs if sc["open_device"]]
    if devices:
        out.append(f"端末が未定の画面: {len(devices)} 画面{_asked(devices)}")
    return out


def who_text(sc: dict, m: dict) -> str:
    """使う人を 1 つの文にする。全員・社内の全員・社外の全員はまとめて言う。"""
    got = set(sc["users"])
    if not got:
        return "未定"
    if len(got) > 1 and got == set(m["users"]):
        return "全員"
    if len(got) > 1 and got == set(m["internal"]):
        return "社内の全員"
    if len(got) > 1 and got == set(m["external"]):
        return f"{m['ext_label']}の全員"
    return "、".join(m["users"][u]["name"] for u in sc["users"])


def segments(m: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """(社内の画面, 社外の画面, 共通の画面)。社内と社外は業務の組ごと（組の順は、組の一番早い業務の順）、共通は種類の順。"""
    def grouped(rows):
        first: dict[str, int] = {}
        for sc in rows:
            first[sc["group"]] = min(sc["order"], first.get(sc["group"], sc["order"]))
        names = sorted(first, key=lambda g: first[g])
        return sorted(rows, key=lambda sc: names.index(sc["group"]))

    rank = {t: k for k, t in enumerate(COMMON_ORDER)}
    return (grouped([s for s in m["screens"] if s["side"] == "internal"]), grouped([s for s in m["screens"] if s["side"] == "external"]),
            sorted((s for s in m["screens"] if s["side"] == "common"), key=lambda s: rank.get(s["type"], len(rank))))


def devices_word(devices: list[str]) -> str:
    """端末の並び（TBD は「未定」）。3 つを超える長さになるときは、スマートフォンをスマホと書いて 1 行に入れる。"""
    words = ["未定" if is_tbd(d) else "スマホ" if d == "スマートフォン" and len(devices) > 2 else d for d in devices]
    words = list(dict.fromkeys(words))
    return "・".join(words) or "未定"
