"""クラウドの構成図（cloud_overview）。オーナー指示 2026-12-21「インフラ方針書にクラウド環境の全体図がほしい。
AWS で使用するサービスやサーバの立ち位置やどういったことをしているなどがどこにも絵になっていない」。

- 原本: インフラ方針（infra-policy.yaml）の cloud（提供元・アカウント・地域・ゾーン・どの環境か）・components（構成の要素）・
  flows（通信の流れ）。インフラ方針書（DOC-I01）第 2 部の図。
- 詳しい版（of: design）: インフラ設計（infra-design.yaml）の network（area でサブネットの区画に当てる）・traffic（flow で
  通信の流れに当てる）・services（component で要素に当てる）を重ね、サブネットのアドレス・ポート・大きさと台数を足す。
  インフラ設計書（DOC-I02）第 2 部の図。
- 描き方: アカウント（クラウド）→ 地域 → VPC → ゾーンの帯 → サブネットの升の入れ子に要素を置き、利用者を左、外部のシステムを右、
  地域のサービス（VPC の外）を VPC の下に置く。複数のゾーンに置く要素は、2 つ目からのゾーンにも同じ名前の箱（写し）を描く。
  線は箱を避ける直角の道（格子の上の最短の道。曲がり・ほかの線との交わり・重なり・すぐ隣を並んで走ること・枠の線の上を走ることに罰を
  付ける。向かい合う箱はまっすぐ結ぶ口を足す）で引き、残った重なり・枠の線に沿う所は nudge で間を取ってずらす。線の名前は
  線・箱・枠に重ならない所に置く。置けなければ図から外して注記に出す。
  2026-12-21 追い: スライドで線が束になって同じ所を走る・回り込む・枠の線に沿う・「ロードバ／ランサー」と語の途中で折れる、の指摘を直した。
- アイコン: templates/icons/icons.yaml（tech の名前・別名から）。AWS 以外・対応の無い技術はアイコン無しの箱で描く。

HTML は tools/diagrams.py の KINDS、スライドは tools/render_slides.py の type: cloud_overview に、infra_docs から足す。
"""
from __future__ import annotations

import bisect
import heapq
import operator
import pathlib
import re
import tempfile
import id_shapes
import pdf_guard

AREAS = {   # 区画 → 人が読む名前（表の升・図の見出し）
    "user": "利用者", "edge": "入口（地域の外）", "public": "公開のサブネット", "app": "アプリのサブネット",
    "data": "DB のサブネット", "regional": "地域のサービス（VPC の外）", "external": "外部のシステム",
}
VPC_AREAS = ("public", "app", "data")
HEAD = {"public": "公開のサブネット", "app": "アプリのサブネット", "data": "DB のサブネット"}
ALL_ZONES = ("all", "すべて", "全部")
STACK = 4.0         # 重ねた箱（すべてのゾーンに置く要素）の後ろの箱のずれ
MIN_PT = 8          # 字の下限（templates/style.yaml の size.cloud_overview.slide_min と同じ）


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _rows(v) -> list[dict]:
    return [r for r in (v or []) if isinstance(r, dict)] if isinstance(v, list) else []


def _list(v) -> list:
    if v is None or v == "":
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def area_text(v) -> str:
    """表の升: 区画の値 → 言葉（区画でない値はそのまま）。"""
    return AREAS.get(_s(v), _s(v))


def zones_text(v) -> str:
    return "すべてのゾーン" if _s(v) in ALL_ZONES else _s(v)


# ---------------------------------------------------------------- 検査（spec_check の I4・I5・I3）
PROVIDERS = {"AWS": ("AWS", "Amazon Web Services"), "Azure": ("Azure",), "Google Cloud": ("Google Cloud", "GCP")}


def _providers(text: str) -> set[str]:
    return {k for k, words in PROVIDERS.items() if any(re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", text) for w in words)}


def check(policy: dict | None, architecture: dict | None = None, tech_stack: dict | None = None,
          release: str | None = None) -> list[tuple[str, str, str]]:
    """I4 クラウドの構成図の原本（infra-policy.yaml の cloud・components・flows）/ I5 方式設計・技術スタックとの食い違い。
    I4: 構成の要素が無い・提供元が無い・通信の流れが無い（警告）、
        ID が無い・重なる・名前が無い・知らない区画・無い要素を指す流れ（エラー）。
    I5（警告）: 要素の根拠の方式（source の AR）が方式設計に無い・その方式が要素の技術と同じ種類の技術を挙げているのに、どれとも違う・
        方式設計か技術スタックが挙げるクラウドが、構成図の提供元と違う（候補を並べた行は、提供元がその中にあれば見ない）。"""
    out: list[tuple[str, str, str]] = []
    if not isinstance(policy, dict) or not policy:
        return out      # 方針そのものが無いことは I1 が言う
    soft = "warn"   # 重さは優先度の表（check_levels）
    comps = _rows(policy.get("components"))
    cloud = policy.get("cloud") if isinstance(policy.get("cloud"), dict) else {}
    if not comps:
        out.append((soft, "I4", "クラウドの構成図の原本（構成の要素 components）が無い。インフラ方針書の第 2 部に、クラウドの中のどこに"
                                "どのサービスとサーバを置き、それぞれが何をしているかの図が出ない。infra-planner が cloud・components・flows を書く"))
        return out
    if not _s(cloud.get("provider")):
        out.append((soft, "I4", "クラウドの構成の提供元（cloud.provider）が無い（AWS などのアイコンと枠の名前が出ない）"))
    seen: dict[str, str] = {}
    for i, c in enumerate(comps, 1):
        cid, name = _s(c.get("id")), _s(c.get("name"))
        label = name or cid or f"{i} 行目"
        if not cid:
            out.append(("error", "I4", f"構成の要素「{label}」に ID が無い"))
        elif cid in seen:
            out.append(("error", "I4", f"構成の要素の ID {cid} が 2 つある（{seen[cid]}・{label}）"))
        else:
            seen[cid] = label
        if not name:
            out.append(("error", "I4", f"構成の要素 {cid or f'{i} 行目'} に名前が無い"))
        if _s(c.get("area")) not in AREAS:
            out.append(("error", "I4", f"構成の要素「{label}」の置き場所の区画「{_s(c.get('area')) or '無し'}」を知らない"
                                       f"（使えるもの: {'・'.join(f'{k}（{v}）' for k, v in AREAS.items())}）"))
        elif _s(c.get("area")) not in ("user", "external") and not _s(c.get("does")):
            out.append(("warn", "I4", f"構成の要素「{label}」にしていること（does）が無い"))
        if _s(c.get("zones")) in ALL_ZONES and len(_list(cloud.get("zones"))) < 2:
            out.append(("warn", "I4", f"構成の要素「{label}」はすべてのゾーンに置くが、クラウドの構成のゾーン（cloud.zones）が 2 つ未満"))
    flows = _rows(policy.get("flows"))
    if not flows:
        out.append((soft, "I4", "クラウドの構成図の通信の流れ（flows）が無い（利用者 → 入口 → アプリ → データ・外部の矢印が出ない）"))
    fseen: set[str] = set()
    for i, f in enumerate(flows, 1):
        fid = _s(f.get("id")) or f"{i} 行目"
        if _s(f.get("id")) in fseen:
            out.append(("error", "I4", f"通信の流れの ID {fid} が 2 つある"))
        fseen.add(_s(f.get("id")))
        for k, lab in (("from", "元"), ("to", "行き先")):
            if _s(f.get(k)) not in seen:
                out.append(("error", "I4", f"通信の流れ {fid} の{lab}「{_s(f.get(k)) or '無し'}」が構成の要素に無い"))
    # I5 方式設計（要件の architecture.yaml）・技術スタック（設計の tech-stack.yaml）との食い違い
    import diagrams as DG
    ar = {_s(r.get("id")): r for r in _rows((architecture or {}).get("items"))} if isinstance(architecture, dict) else {}
    for c in comps:
        label = _s(c.get("name")) or _s(c.get("id"))
        mine_ic = [ic for ic in DG.find_tech(_s(c.get("tech"))) if ic.get("category") != "Group"] if _s(c.get("tech")) else []
        mine = [ic["name"] for ic in mine_ic]
        cats = {ic.get("category") for ic in mine_ic}
        for a in _list(c.get("source")):
            a = _s(a)
            if not a.startswith("AR-"):
                continue
            if ar and a not in ar:
                out.append(("warn", "I5", f"構成の要素「{label}」の根拠 {a} が方式設計（要件定義）に無い"))
                continue
            row = ar.get(a)
            if not row or not mine:
                continue
            # 同じ種類（icons.yaml の category。例: Containers・Database）の技術を方式が挙げていて、要素の技術がどれとも違うとき
            named = [ic["name"] for ic in DG.find_tech(_s(row.get("choice"))) if ic.get("category") in cats]
            if named and not set(mine) & set(named):
                out.append(("warn", "I5", f"構成の要素「{label}」は {'・'.join(mine)} を使うが、根拠の方式 {a} は {'・'.join(named)} を挙げている"
                                          "（どちらかを直す。方式を変えたなら方式設計の方を直す）"))
    prov = _providers(_s(cloud.get("provider")))
    if prov:
        for name, rows, txt in (("方式設計", _rows((architecture or {}).get("items")) if isinstance(architecture, dict) else [], "choice"),
                                ("技術スタック", _rows((tech_stack or {}).get("items")) if isinstance(tech_stack, dict) else [], "choice")):
            for r in rows:
                if _s(r.get("status")) in ("削除", "却下"):
                    continue
                got = _providers(_s(r.get(txt)))
                if got and not got & prov:
                    out.append(("warn", "I5", f"{name}の {_s(r.get('id'))} は {'・'.join(sorted(got))} を挙げるが、クラウドの構成図の提供元は"
                                              f" {_s(cloud.get('provider'))}"))
    return out


def check_design_refs(policy: dict | None, design: dict | None) -> list[tuple[str, str, str]]:
    """I3（エラー）: インフラ設計の行が当てる構成図の区画（network の area）・通信の流れ（traffic の flow）・要素（services の component）
    がインフラ方針に無い。"""
    out: list[tuple[str, str, str]] = []
    if not isinstance(design, dict) or not isinstance(policy, dict):
        return out
    comps = {_s(c.get("id")) for c in _rows(policy.get("components"))}
    flows = {_s(f.get("id")) for f in _rows(policy.get("flows"))}
    for key, field, ok, what in (("network", "area", set(VPC_AREAS), "サブネットの区画（public・app・data）"),
                                 ("traffic", "flow", flows, "インフラ方針の通信の流れ"),
                                 ("services", "component", comps, "インフラ方針の構成の要素")):
        for r in _rows(design.get(key)):
            v = _s(r.get(field))
            if v and v not in ok:
                out.append(("error", "I3", f"インフラ設計の {_s(r.get('id')) or _s(r.get('name'))} が当てる「{v}」が{what}に無い"))
    return out


# ---------------------------------------------------------------- 原本 → 図の中身
def model(policy: dict | None, design: dict | None = None, numbered: bool = False) -> dict | None:
    """図の中身。components が無ければ None（図を描かない）。design を渡すと詳しい版。
    numbered: 図だけの頁（オーナー決定 146）。箱は名前と番号だけ、線は F の番号にし、説明は次の頁の表に回す。
    番号は原本の components・flows の並びの順（次の頁の表の行と同じ）。"""
    pol = policy if isinstance(policy, dict) else {}
    comps = _rows(pol.get("components"))
    if not comps:
        return None
    cloud = pol.get("cloud") if isinstance(pol.get("cloud"), dict) else {}
    provider = _s(cloud.get("provider"))
    zones = [_s(z) for z in _list(cloud.get("zones")) if _s(z)]
    env = _s(cloud.get("env"))
    nodes, seen, guessed = [], set(), []
    for no, c in enumerate(comps, 1):
        cid = _s(c.get("id"))
        if not cid or cid in seen:
            continue
        seen.add(cid)
        area = _s(c.get("area"))
        if area not in AREAS:
            guessed.append(f"{_s(c.get('name')) or cid} の区画（{area or '無し'}）を地域のサービスとした")
            area = "regional"
        nodes.append({"id": cid, "name": _s(c.get("name")) or cid, "tech": _s(c.get("tech")), "area": area,
                      "does": "" if numbered else _s(c.get("does")), "multi": _s(c.get("zones")) in ALL_ZONES and len(zones) > 1,
                      "extra": "", "mark": str(no) if numbered else cid})
    import diagrams as DG
    for n in nodes:
        ic = DG.find_tech(n["tech"]) if n["tech"] else []
        n["icon"] = ic[0] if ic else ({"person": True} if n["area"] == "user" else None)
    ids = {n["id"] for n in nodes}
    flows = []
    for i, f in enumerate(_rows(pol.get("flows")), 1):
        a, b = _s(f.get("from")), _s(f.get("to"))
        if a in ids and b in ids and a != b:
            flows.append({"id": _s(f.get("id")) or f"#{i}", "from": a, "to": b, "label": f"F{i}" if numbered else _s(f.get("what"))})
    heads = {a: "" for a in VPC_AREAS}
    if isinstance(design, dict):
        by = {n["id"]: n for n in nodes}
        for s in _rows(design.get("services")):
            n = by.get(_s(s.get("component")))
            if n and (not env or _s(s.get("env")) in ("", env)):
                parts = [p for p in (_s(s.get("size")), _s(s.get("units")) and f"台数 {_s(s.get('units'))}") if p and p not in ("—", "-")]
                n["extra"] = "・".join(parts)
        for r in _rows(design.get("network")):
            a = _s(r.get("area"))
            if a in heads and (not env or _s(r.get("env")) in ("", env)) and _s(r.get("cidr")):
                parts = [x.strip() for x in re.split(r"[・、,]", _s(r.get("cidr"))) if x.strip()]
                if len(parts) == len(zones) > 1:   # ゾーンごとのアドレス: 「1a 10.50.0.0/24」の行にする
                    short = [(re.search(r"[（(]([^）)]+)[）)]", z) or re.search(r"(.+)", z)).group(1) for z in zones]
                    heads[a] = "\n".join(f"{z} {c}" for z, c in zip(short, parts))
                else:
                    heads[a] = _s(r.get("cidr"))
        fl = {f["id"]: f for f in flows}
        for t in _rows(design.get("traffic")):
            f = fl.get(_s(t.get("flow")))
            if f and (not env or _s(t.get("env")) in ("", env)):
                port = _s(t.get("port"))
                f["label"] = " ".join(x for x in (_s(t.get("id")), port and f"ポート {port}") if x) or f["label"]
    aws = bool(re.match(r"(?i)\s*(aws|amazon)", provider))
    return {"provider": provider, "aws": aws, "account": _s(cloud.get("account")), "region": _s(cloud.get("region")),
            "zones": zones, "env": env, "nodes": nodes, "flows": flows, "heads": heads, "guessed": guessed,
            "detail": isinstance(design, dict), "numbered": numbered}


def node_lines(n: dict, copy: str = "", compact: bool = False) -> list[tuple[str, str]]:
    """箱の中の行（種類, 文字）。種類: name・sub・id。写し（2 つ目からのゾーン）は名前と ID だけ。"""
    if copy:
        return [("name", n["name"]), ("id", f"{n.get('mark', n['id'])}（{copy}）")]
    out = [("name", n["name"])]
    if n["does"] and not compact:
        out.append(("sub", n["does"]))
    if n["extra"]:
        out.append(("sub", n["extra"]))
    return out


def _by_link(nodes: list[dict], flows: list[dict], pos: dict) -> list[dict]:
    """つながる相手の位置（pos: ID → 座標）の平均の順に並べる（線を短く・交わりを少なく）。相手の位置が無いものは元の順で後ろ。"""
    def key(ix_n):
        i, n = ix_n
        ps = [pos[f["to"] if f["from"] == n["id"] else f["from"]] for f in flows
              if n["id"] in (f["from"], f["to"]) and (f["to"] if f["from"] == n["id"] else f["from"]) in pos]
        return (0, sum(ps) / len(ps), i) if ps else (1, 0, i)
    return [n for _, n in sorted(enumerate(nodes), key=key)]


_WORDS: dict[str, list[str]] = {}


def words(t: str) -> list[str]:
    """折ってよい位置（tools/line_breaks.py の boundaries: 文節の区切りと句読点・「・」の後）で分けた塊。この中では折らない。"""
    if t not in _WORDS:
        try:
            import line_breaks as LB
            b = sorted(LB.boundaries(t))
            _WORDS[t] = [w.strip() for w in (t[i:j] for i, j in zip([0] + b, b + [len(t)])) if w.strip()]
        except MemoryError:
            raise
        except Exception:   # budoux が無いとき: 空白で分ける
            _WORDS[t] = t.split() or [t]
    return _WORDS[t]


def word_fits(t: str, w: float, z: float, measure) -> bool:
    """t のどの塊も、幅 w の 1 行に入るか（入らない塊は語の途中で折れる。オーナー指摘「ロードバ／ランサー」）。"""
    one = measure("あ", w, z) + 0.01
    return all(measure(x, w, z) <= one for x in words(t))


def box_parts(lines, bw, pt, spt, ipt, IS, ip, measure, words_ok: bool = False) -> tuple[float, float, float, bool]:
    """箱の中の寸法: (名前の幅, 名前の段の高さ, 残りの行の高さ, 名前をアイコンの下に置くか)。
    名前はアイコンの右、残りはアイコンの下に箱の幅いっぱい。アイコンの右では語の途中で折れる名前（「ロードバランサー」）は、
    箱の幅いっぱいなら折らずに入るとき、アイコンの下に置く（words_ok: 文節の区切りで折る描き手のとき。スライド）。"""
    full = bw - 2 * ip
    nw = full - (IS + 4 if IS else 0)
    name = next((t for k, t in lines if k == "name"), "")
    below = words_ok and bool(IS) and not word_fits(name, nw, pt, measure) and word_fits(name, full, pt, measure)
    head = IS + 2 + measure(name, full, pt) if below else max(IS, measure(name, nw, pt))
    rest = sum(measure(t, full, spt if k == "sub" else ipt) for k, t in lines if k != "name")
    return (full if below else nw), head, rest, below


def broken_words(lay: dict, measure) -> list[str]:
    """語の途中で折れる箱の ID（名前・していること・大きさの行のどれかの塊が、置く幅の 1 行に入らない）。"""
    out = []
    IS = lay["icon"]
    for b in lay["boxes"]:
        if b["copy"]:
            continue
        isz = IS if b["node"].get("icon") else 0
        nw, _, _, _ = box_parts(b["lines"], b["w"], lay["pt"], lay["spt"], lay["ipt"], isz, lay["ip"], measure, True)
        full = b["w"] - 2 * lay["ip"]
        size = {"name": lay["pt"], "sub": lay["spt"], "id": lay["ipt"]}
        if any(not word_fits(t, nw if k == "name" else full, size[k], measure) for k, t in b["lines"] if k != "id"):
            out.append(b["node"]["id"])
    return out


def labels_of(m: dict) -> dict:
    """枠の見出し。"""
    prov = m["provider"] or "クラウド"
    cloud = prov + (f"（{m['account']}）" if m["account"] else "")
    region = "地域" + (f": {m['region']}" if m["region"] else "")
    vpc = "VPC（仮想のネットワーク）" if m["aws"] else "仮想のネットワーク"
    return {"cloud": cloud, "region": region, "vpc": vpc}


# ---------------------------------------------------------------- 配置
def layout(m: dict, *, W: float, pt: float, measure, textw, icons: bool = True, compact: bool = False, rcols: int = 0,
           split: bool = False, zmerge: bool = False, words_ok: bool = False) -> dict:
    """配置（単位はスライドなら pt、HTML なら px）。measure(文字, 幅, 字) → 高さ、textw(文字, 字) → 1 行の幅。
    rcols: 地域のサービス（VPC の外）を VPC の右に rcols 列で置く。0 は VPC の下に横に並べる。
    split: VPC のサブネットに箱が 2 つ以上あれば、そのサブネットを 2 列にして横に並べる（縦を詰める）。
    zmerge: ゾーンの帯を 1 つにまとめ、すべてのゾーンに置く要素は写しの代わりに重ねた箱（影）で示す（縦を詰める）。
    返す: {w, h, pt, frames: [{kind, x, y, w, h, label}], heads, boxes: [{id, node, copy, x, y, w, h, lines}], obstacles, …}。
    線と線の名前は route_all・place_labels で足す。"""
    spt, ipt = max(MIN_PT, pt - 1.5), max(MIN_PT, pt - 2)
    g = max(24.0, pt * 2.8)          # 列の間の通り道
    pad = max(6.0, pt * 0.7)
    IS = pt * 1.9 if icons else 0.0   # アイコンの大きさ
    ip = pad * 0.55                    # 箱の内側の余白
    tag_h = ipt * 1.3 + 2              # 箱の ID の札の高さ
    it = max(ip, tag_h / 2 + 3)        # 箱の上の内側の余白（右上の ID の札の下から字を始める）
    by = {a: [n for n in m["nodes"] if n["area"] == a] for a in AREAS}
    vcols = [a for a in VPC_AREAS if by[a]]
    has_u, has_e, has_x, has_r = bool(by["user"]), bool(by["edge"]), bool(by["external"]), bool(by["regional"])
    region_on = bool(vcols or has_r)
    rk = max(1, rcols) if has_r and (rcols or not vcols) else 0     # 右に置く地域のサービスの列の数
    # 横の並び: [利用者] 通り道 (クラウド [入口] 通り道 (地域 (VPC 公開 | アプリ | DB) [地域のサービス]) ) 通り道 [外部]
    tok: list[tuple] = []
    if has_u:
        tok += [("col", "user"), ("gap",)]
    tok.append(("open", "cloud"))
    if has_e:
        tok.append(("col", "edge"))
        if region_on:
            tok.append(("gap",))
    if region_on:
        tok.append(("open", "region"))
        if vcols:
            tok.append(("open", "vpc"))
            for i, a in enumerate(vcols):
                tok += ([("gap",)] if i else []) + [("col", a)]
            tok.append(("close", "vpc"))
        for i in range(rk):
            tok += ([("gap",)] if i or vcols else []) + [("col", f"r{i}")]
        tok.append(("close", "region"))
    tok.append(("close", "cloud"))
    if has_x:
        tok += [("gap",), ("col", "external")]
    weight = {"user": 0.8, "external": 0.8}
    ksub = {a: (2 if split and len(by[a]) >= 2 else 1) for a in VPC_AREAS}
    weight.update({a: float(k) for a, k in ksub.items() if k > 1})
    cols_seq = [t[1] for t in tok if t[0] == "col"]

    order = {c: k for k, c in enumerate(cols_seq)}
    node_col: dict[str, int] = {}
    for n in m["nodes"]:
        a_ = n["area"]
        if a_ == "regional" and rk:
            continue
        node_col[n["id"]] = order.get(a_, -1)

    def gap_need(i: int) -> float:
        """通り道 i（tok の位置）の幅: すぐ隣の列の箱と、通り道の向こう側の箱を結ぶ線の名前（入らなければ ID）が入る幅。
        名前が g の 2 倍を超えるときは ID の幅。地域のサービスを右の列に置くときは、どの列に入るかまだ決まらないので、その列の全部の箱を数える。"""
        li = sum(1 for t in tok[:i] if t[0] == "col") - 1     # 左の列の番号
        ri = li + 1
        def side(nid):
            k = node_col.get(nid)
            if k is None and rk:   # 右に置く地域のサービス: r0..rk-1 のどれか
                return [order[f"r{c}"] for c in range(rk)]
            return [k] if k is not None else []
        need = g
        for f in m["flows"]:
            a_, b_ = side(f["from"]), side(f["to"])
            for x_, y_ in ((a_, b_), (b_, a_)):
                if any(k == li for k in x_) and any(k >= ri for k in y_) or any(k == ri for k in x_) and any(k <= li for k in y_):
                    w_ = textw(f["label"], ipt) + 16 if f["label"] else 0
                    need = max(need, w_ if w_ <= g * 2.0 else textw(f["id"], ipt) + 16)
        return need

    gw = {i: gap_need(i) for i, t in enumerate(tok) if t[0] == "gap"}
    fixed = sum(gw.values()) + pad * sum(1 for t in tok if t[0] in ("open", "close"))
    sh_ = STACK if zmerge and len(m["zones"]) > 1 else 0.0

    def word_w(n) -> float:
        """箱の字を語の途中で折らずに置くのに要る箱の幅（いちばん長い塊。名前はアイコンの下に置けば幅いっぱい）。"""
        w_ = 0.0
        for k, t in node_lines(n, "", compact):
            z = pt if k == "name" else spt if k == "sub" else ipt
            w_ = max([w_] + [textw(x, z) for x in words(t)])
        return w_ + 2 * ip + 1

    need_col: dict[str, float] = {}
    for c in cols_seq:
        ns = [n for n in m["nodes"] if n["area"] == c] if not c.startswith("r") or c not in [f"r{k}" for k in range(rk)] else by["regional"]
        if ns:
            k_ = ksub.get(c, 1)
            need_col[c] = k_ * (max(word_w(n) for n in ns) + (sh_ if c in VPC_AREAS else 0.0)) + (k_ - 1) * pad
        if c in VPC_AREAS and m["heads"].get(c):   # サブネットの見出しの行（「1a 10.50.10.0/24」は 1 つの塊）
            need_col[c] = max(need_col.get(c, 0.0), max(textw(x, spt) for ln in m["heads"][c].split("\n") for x in words(ln)) + 7)
    for _ in range(4 if words_ok else 0):   # 語が入らない列は重みを上げる（ほかの列が細くなるので数回まわす。スライドだけ: HTML の折り返しは文節を見ない）
        unit = min(pt * 14.5, (W - fixed) / max(1.0, sum(weight.get(c, 1.0) for c in cols_seq)))
        grow = {c: nd / unit for c, nd in need_col.items() if unit * weight.get(c, 1.0) < nd - 0.01}
        if not grow:
            break
        weight.update(grow)
    unit = min(pt * 14.5, (W - fixed) / max(1.0, sum(weight.get(c, 1.0) for c in cols_seq)))
    col, colw, opened = {}, {}, {}
    x = 0.0
    for i, t in enumerate(tok):
        if t[0] == "col":
            col[t[1]], colw[t[1]] = x, unit * weight.get(t[1], 1.0)
            x += colw[t[1]]
        elif t[0] == "gap":
            x += gw[i]
        elif t[0] == "open":
            opened[t[1]] = x
            x += pad
        else:
            x += pad
            opened[t[1] + "_r"] = x
    width = x
    cloud_x, cloud_r = opened["cloud"], opened["cloud_r"]
    region_x, region_r = opened.get("region", 0.0), opened.get("region_r", 0.0)
    vpc_x, vpc_r = opened.get("vpc", 0.0), opened.get("vpc_r", 0.0)

    def box_h(lines, bw, n, copy=False) -> float:
        """箱の高さ: 左上にアイコン、その右に名前、その下に残りの行（箱の幅いっぱい）。写しは名前の 1 段だけ。"""
        if copy:
            return measure(lines[0][1], bw - 2 * ip, spt) + 2 * ip
        return sum(box_parts(lines, bw, pt, spt, ipt, IS if n.get("icon") else 0, ip, measure, words_ok)[1:3]) + ip + it + 2

    frames, heads, boxes = [], [], []
    lh = max(spt * 1.3 + 4, IS * 0.7 + 2 if icons and m["aws"] else 0)   # 枠の名前の札の高さ（札は枠の上の線にまたがせる）
    names = labels_of(m)

    def lab_w(kind: str) -> float:
        return (IS * 0.7 + 4 if icons and m["aws"] and kind in ("cloud", "region", "vpc") else 0) + textw(names.get(kind, ""), spt) + 10

    def lab_x(f: dict) -> float:
        return f.get("lx", f["x"] + 6)

    def child_top(parent: dict, child: dict) -> float:
        """子の枠の上の線: 親の札と子の札が横に重ならなければ、親の札の中ほどまで上げる（縦を詰める）。
        重なるときは子の札を親の札の右へずらし、子の枠の幅に入らなければ下げる。"""
        px1 = lab_x(parent) + lab_w(parent["kind"])
        cx0 = child["x"] + 6
        if cx0 < px1 + 6:
            if px1 + 8 + lab_w(child["kind"]) <= child["x"] + child_w(child) - 6:
                child["lx"] = px1 + 8
            else:
                return parent["y"] + lh + 3
        return parent["y"] + lh / 2 + pad * 0.5

    def child_w(f: dict) -> float:
        return {"region": region_r - region_x, "vpc": vpc_r - vpc_x}.get(f["kind"], 0.0)

    y = lh / 2
    cloud = {"kind": "cloud", "x": cloud_x, "y": y, "label": names["cloud"]}
    frames.append(cloud)
    y += lh / 2 + pad * 0.5
    top_nodes = y          # 入口の列・利用者・外部の上の端（帯の中の箱にそろえる）
    inner_top = y
    if region_on:
        region = {"kind": "region", "x": region_x, "y": 0.0, "label": names["region"]}
        rtop = region["y"] = child_top(cloud, region)
        frames.append(region)
        y = rtop + lh / 2 + pad * 0.5
        inner_top = y
    if vcols:
        vf = {"kind": "vpc", "x": vpc_x, "y": 0.0, "label": names["vpc"]}
        vtop = vf["y"] = child_top(region, vf)
        frames.append(vf)
        y = vtop + lh / 2 + 2
        hh = max(sum(measure(s, colw[a] - 6, spt) + 1 for s in (HEAD[a] + (f"\n{m['heads'][a]}" if m["heads"].get(a) else "")).split("\n"))
                 for a in vcols)
        for a in vcols:
            heads.append({"x": col[a], "y": y, "w": colw[a], "h": hh, "text": HEAD[a] + (f"\n{m['heads'][a]}" if m["heads"].get(a) else "")})
        y += hh + pad * 0.3
        zones = m["zones"] or [""]
        stack = zmerge and len(zones) > 1
        if stack:
            zones = ["・".join(zones)]
        sh = STACK if stack else 0.0   # 重ねた箱の影のずれ
        for bi, z in enumerate(zones):
            band_y = y + (lh / 2 if z else 0)
            y = band_y + (lh / 2 + pad * 0.3 if z else 0)
            if bi == 0:
                top_nodes = y + max(pad * 0.5, tag_h / 2 + 2)
            cell_top = y + max(pad * 0.5, tag_h / 2 + 2)   # 箱の右上の ID の札が、升の線にかからない
            hmax = 0.0
            for a in vcols:
                k = ksub[a]
                sw = (colw[a] - (k - 1) * pad) / k
                yy = [cell_top] * k
                for j, n in enumerate(by[a]):
                    if bi > 0 and not n["multi"]:
                        continue
                    c = j % k
                    lines = [("name", n["name"])] if bi else node_lines(n, "", compact)
                    h = box_h(lines, sw - sh, n, copy=bool(bi))
                    boxes.append({"id": n["id"] + (f"#{bi + 1}" if bi else ""), "node": n, "copy": bool(bi), "x": col[a] + c * (sw + pad),
                                  "y": yy[c], "w": sw - sh, "h": h, "lines": lines, "stack": stack and n["multi"]})
                    yy[c] += h + sh + max(pad, tag_h / 2 + 3)
                hmax = max(hmax, max(yy) - max(pad, tag_h / 2 + 3) - cell_top)
            hmax = max(hmax, pt * 1.6)
            for a in vcols:
                frames.append({"kind": "subnet", "x": col[a] - pad * 0.5, "y": cell_top - pad * 0.5, "w": colw[a] + pad,
                               "h": hmax + pad, "label": "", "area": a})
            y = cell_top + hmax + pad * 0.5
            if z:
                frames.append({"kind": "zone", "x": vpc_x + pad * 0.35, "y": band_y, "w": vpc_r - vpc_x - pad * 0.7,
                               "h": y + pad * 0.3 - band_y, "label": z})
            y += pad * 0.6
        vf["w"], vf["h"] = vpc_r - vpc_x, y - vf["y"]
    vpc_bottom = y
    if has_r:
        rs = _by_link(by["regional"], m["flows"], {b["id"]: (b["x"] if rk else b["x"] + b["w"] / 2) for b in boxes} if not rk else
                      {b["id"]: b["y"] + b["h"] / 2 for b in boxes})
        if rk:   # VPC の右に rk 列。上から順に、列ごとに詰める
            per = -(-len(rs) // rk)
            for c in range(rk):
                yy = inner_top
                for n in rs[c * per:(c + 1) * per]:
                    lines = node_lines(n, "", compact)
                    h = box_h(lines, colw[f"r{c}"], n)
                    boxes.append({"id": n["id"], "node": n, "copy": False, "x": col[f"r{c}"], "y": yy, "w": colw[f"r{c}"], "h": h,
                                  "lines": lines})
                    yy += h + g * 0.55
                y = max(y, yy - g * 0.55 + pad)
        else:    # VPC の下に横に並べる（入らなければ段を分け、段ごとの数をそろえる）
            y += g
            inner_x, inner_w = region_x + pad, region_r - region_x - 2 * pad
            per = len(rs)
            while per > 1 and (inner_w - (per - 1) * g * 0.6) / per < pt * 7.0:
                per -= 1
            per = -(-len(rs) // -(-len(rs) // per))
            rw = min(unit, (inner_w - (per - 1) * g * 0.6) / per)
            gap = (inner_w - per * rw) / max(1, per - 1) if per > 1 else 0
            for k in range(0, len(rs), per):
                row = rs[k:k + per]
                hs = [box_h(node_lines(n, "", compact), rw, n) for n in row]
                for j, (n, h) in enumerate(zip(row, hs)):
                    boxes.append({"id": n["id"], "node": n, "copy": False, "x": inner_x + j * (rw + gap), "y": y, "w": rw, "h": h,
                                  "lines": node_lines(n, "", compact)})
                y += max(hs) + g * 0.7
            y += pad - g * 0.7
    y = max(y, vpc_bottom)
    if region_on:
        rf = next(f for f in frames if f["kind"] == "region")
        rf["w"], rf["h"] = region_r - region_x, y + pad * 0.5 - rf["y"]
        y += pad * 0.5
    for a in ("edge", "user", "external"):
        yy = top_nodes
        placed_y = {b["id"]: b["y"] + b["h"] / 2 for b in boxes}
        for n in (_by_link(by[a], m["flows"], placed_y) if a != "edge" else by[a]):
            lines = node_lines(n, "", compact)
            h = box_h(lines, colw[a], n)
            boxes.append({"id": n["id"], "node": n, "copy": False, "x": col[a], "y": yy, "w": colw[a], "h": h, "lines": lines})
            yy += h + g * 0.8
        if a == "edge":
            y = max(y, yy - g * 0.8 + pad)
    cf = frames[0]
    cf["w"], cf["h"] = cloud_r - cloud_x, y + pad * 0.5 - cf["y"]
    H = max([cf["y"] + cf["h"]] + [b["y"] + b["h"] for b in boxes])
    for f in frames:   # 札の場所（枠の上の線にまたがる。線が通らない所）
        if f["kind"] in ("cloud", "region", "vpc", "zone"):
            f["lab"] = (lab_x(f), f["y"] - lh / 2, lab_w(f["kind"]) if f["kind"] != "zone" else textw(f["label"], spt) + 10, lh)
    for b in boxes:   # ID の札: 箱の右上の角、上の線にまたがる（表の行の ID と同じ字。写しには付けない）
        if not b["copy"]:
            tw = max(textw(b["node"].get("mark", b["node"]["id"]), ipt) + 4, tag_h if b["node"].get("mark", "").isdigit() else 0)
            b["tag"] = (b["x"] + b["w"] - tw - 4, b["y"] - tag_h / 2, tw, tag_h)
    obstacles = [(b["x"], b["y"], b["w"] + (STACK if b.get("stack") else 0), b["h"] + (STACK if b.get("stack") else 0), b["id"]) for b in boxes]
    obstacles += [(*b["tag"], "札") for b in boxes if b.get("tag")]
    obstacles += [(*f["lab"], "見出し") for f in frames if f.get("lab")]
    obstacles += [(h_["x"], h_["y"], h_["w"], h_["h"], "見出し") for h_ in heads]
    return {"it": it, "lh": lh, "w": width, "h": H, "pt": pt, "spt": spt, "ipt": ipt, "icon": IS, "pad": pad, "ip": ip, "g": g, "frames": frames,
            "heads": heads, "boxes": boxes, "obstacles": obstacles, "compact": compact, "rcols": rk, "split": split,
            "zmerge": bool(vcols) and zmerge and len(m["zones"]) > 1, "words": words_ok, "numbered": bool(m.get("numbered"))}


# ---------------------------------------------------------------- 線の道（箱を避ける直角の道）
BEND, CROSS, OVERLAP, BORDER, OFF = 14.0, 3000.0, 5000.0, 400.0, 6.0
SHARE, SHARE_K = 10.0, 1.0   # 合わさってよい線（同じ所から出る・同じ所へ入る）どうしでも、同じ道を走ると束になって追えない。
#                              共有する長さを 2 倍に数える罰で別の道へ（残った重なりは nudge で間を取ってずらす）
RUN_MIN, RUN_NEAR = 3.0, 2.0   # 線どうしが間 2 未満で並び、共有する長さが 3 を超えたら「重なって走る」（problems の overlap。
#                                 スライドの検査 render_slides.line_overlaps と同じ決め。単位はスライドなら pt、HTML なら px）
GAP_K = 0.55       # 並んで走る線どうし・線と枠の線の間（字の大きさに掛ける。スライドで 5pt 前後、HTML で 6〜7px）


def _uniq_sorted(vals, eps=0.5) -> list[float]:
    out: list[float] = []
    for v in sorted(vals):
        if not out or v - out[-1] > eps:
            out.append(v)
    return out


def compatible(a: dict, b: dict) -> bool:
    """同じ所から出る・同じ所へ入る線どうしは合わさってよい（tools/render_slides.py の線の交わりの検査と同じ決め）。"""
    return a["from"] == b["from"] or a["to"] == b["to"]


def route_all(lay: dict, flows: list[dict], margin: float | None = None) -> list[dict]:
    """flows（from・to は箱の ID）の道を引く。返す: [{flow, pts}]。箱は線が通らない。曲がり・交わり・重なりに罰。
    引く順で道が変わるので、近い順・遠い順・交わった線を先に、を試し、交わりの少ない（同じなら道の短い）ものを採る。"""
    if not flows:
        return []
    boxes = {b["id"]: b for b in lay["boxes"]}

    def far(f):
        a, b = boxes[f["from"]], boxes[f["to"]]
        return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])

    def score(rs):
        pr = problems(lay, rs)
        return (len(pr["unrouted"]) + len(pr["through"]), len(pr["cross"]), sum(r["cost"] or 0 for r in rs)), pr

    near = sorted(flows, key=far)
    best, best_s = None, None
    tried = [near, list(reversed(near)), sorted(flows, key=lambda f: (-len([1 for g_ in flows if g_["from"] == f["from"]]), far(f)))]
    k, grid = 0, _grid(lay, flows, margin)
    while k < len(tried) and k < 8:
        rs = _route_order(lay, tried[k], margin, grid)
        sc, pr = score(rs)
        if best_s is None or sc < best_s:
            best, best_s = rs, sc
        if sc[0] == 0 and sc[1] == 0:
            break
        bad = {x for pair in pr["cross"] for x in pair}
        if bad and len(tried) < 8:   # 交わった線を先に引く
            first = [f for f in tried[k] if f["id"] in bad]
            tried.append(first + [f for f in tried[k] if f["id"] not in bad])
        k += 1
    best = nudge(lay, best)   # 重なって走る線・枠の線に沿う線を、間を取って並べ直す
    if overlaps(best):        # 狭い通り道で間が取れなければ、間を 6 割にして（重なりの決め RUN_NEAR より広く）もう一度
        best = nudge(lay, best, max(RUN_NEAR + 1.0, _gap(lay) * 0.6))
    by_id = {r["flow"]["id"]: r for r in best}
    return [by_id[f["id"]] for f in flows if f["id"] in by_id]


def _grid(lay: dict, flows: list[dict], margin: float | None = None) -> dict:
    """線が通れる所の表。引く順によらないので、順を変えて比べるときも 1 つの置き方につき 1 回だけ作る。
    点の番号は i * ny + j。moves[点] = [(向き, 隣の点, 辺の番号, 長さ, 枠の線の上か)]（通れる隣だけ。向きは 0 右・1 左・2 下・3 上。
    辺の番号は、左か上の端の点の番号）。"""
    mg = margin if margin is not None else max(5.0, lay["pt"] * 0.6)
    obs = lay["obstacles"]
    W, H = lay["w"], lay["h"]
    ports: dict[str, list[tuple]] = {}
    for b in lay["boxes"]:
        if b["copy"]:
            continue
        x, y, w, h = b["x"], b["y"], b["w"], b["h"]
        sh = STACK if b.get("stack") else 0.0   # 重ねた箱は、右と下の口を後ろの箱の線に置く（自分の影の中から出さない）
        ps = []
        for fr, off in ((0.5, 0.0), (0.3, OFF), (0.7, OFF)):
            ps += [((x + w * fr, y), (x + w * fr, y - mg), 3, off), ((x + sh + w * fr, y + h + sh), (x + sh + w * fr, y + h + sh + mg), 2, off),
                   ((x, y + h * fr), (x - mg, y + h * fr), 1, off), ((x + w + sh, y + sh + h * fr), (x + w + sh + mg, y + sh + h * fr), 0, off)]
        ports[b["id"]] = ps
    by_id = {b["id"]: _outline(b) for b in lay["boxes"] if not b["copy"]}
    face: dict[str, tuple] = {}   # 向かい合う箱どうしの流れ: 曲がらずに入る口（箱の高さ・幅が違っても、重なる範囲の中ほどで結ぶ）
    for f in flows:
        a, b = by_id.get(f["from"]), by_id.get(f["to"])
        if not a or not b:
            continue
        lo, hi = max(a["y"], b["y"]) + mg, min(a["y"] + a["h"], b["y"] + b["h"]) - mg
        if hi > lo and (a["x"] + a["w"] + 2 * mg < b["x"] or b["x"] + b["w"] + 2 * mg < a["x"]):
            yy = (lo + hi) / 2
            r_ = a["x"] < b["x"]
            ax, bx = (a["x"] + a["w"], b["x"]) if r_ else (a["x"], b["x"] + b["w"])
            face[f["id"]] = (((ax, yy), (ax + (mg if r_ else -mg), yy), 0 if r_ else 1, 0.0),
                             ((bx, yy), (bx - (mg if r_ else -mg), yy), 1 if r_ else 0, 0.0))
        lo, hi = max(a["x"], b["x"]) + mg, min(a["x"] + a["w"], b["x"] + b["w"]) - mg
        if hi > lo and (a["y"] + a["h"] + 2 * mg < b["y"] or b["y"] + b["h"] + 2 * mg < a["y"]):
            xx = (lo + hi) / 2
            d_ = a["y"] < b["y"]
            ay, by_ = (a["y"] + a["h"], b["y"]) if d_ else (a["y"], b["y"] + b["h"])
            face[f["id"]] = (((xx, ay), (xx, ay + (mg if d_ else -mg)), 2 if d_ else 3, 0.0),
                             ((xx, by_), (xx, by_ - (mg if d_ else -mg)), 3 if d_ else 2, 0.0))
    xs = [0.0, W]
    ys = [0.0, H]
    for fa, fb in face.values():
        xs += [fa[1][0], fb[1][0]]
        ys += [fa[1][1], fb[1][1]]
    for ox, oy, ow, oh, _ in obs:
        xs += [ox - mg, ox + ow + mg]
        ys += [oy - mg, oy + oh + mg]
    for ps in ports.values():
        for _, (sx, sy), _, _ in ps:
            xs.append(sx)
            ys.append(sy)
    for f in lay["frames"]:   # 枠の線の内と外（枠の線の上を走らない道を用意する）
        if "w" in f:
            xs += [f["x"] - mg * 0.8, f["x"] + mg * 0.8, f["x"] + f["w"] - mg * 0.8, f["x"] + f["w"] + mg * 0.8]
            ys += [f["y"] - mg * 0.8, f["y"] + mg * 0.8, f["y"] + f["h"] - mg * 0.8, f["y"] + f["h"] + mg * 0.8]
    xs = [v for v in _uniq_sorted(xs) if -0.1 <= v <= W + 0.1]
    ys = [v for v in _uniq_sorted(ys) if -0.1 <= v <= H + 0.1]
    xs = _uniq_sorted(xs + [(a + b) / 2 for a, b in zip(xs, xs[1:]) if b - a > 3 * mg])
    ys = _uniq_sorted(ys + [(a + b) / 2 for a, b in zip(ys, ys[1:]) if b - a > 3 * mg])
    nx, ny = len(xs), len(ys)
    infl = [(ox - mg + 0.01, oy - mg + 0.01, ox + ow + mg - 0.01, oy + oh + mg - 0.01) for ox, oy, ow, oh, _ in obs]

    def inside(px, py) -> bool:
        return any(a < px < c and b < py < d for a, b, c, d in infl)

    ok = [[not inside(xs[i], ys[j]) for j in range(ny)] for i in range(nx)]
    hfree = [[False] * ny for _ in range(nx)]   # (i, j) → (i+1, j)
    vfree = [[False] * ny for _ in range(nx)]   # (i, j) → (i, j+1)
    for j in range(ny):
        yv = ys[j]
        row = [(a, c) for a, b, c, d in infl if b < yv < d]
        for i in range(nx - 1):
            if ok[i][j] and ok[i + 1][j]:
                x1, x2 = xs[i], xs[i + 1]
                hfree[i][j] = not any(a < x2 and x1 < c for a, c in row)
    for i in range(nx):
        xv = xs[i]
        colm = [(b, d) for a, b, c, d in infl if a < xv < c]
        for j in range(ny - 1):
            if ok[i][j] and ok[i][j + 1]:
                y1, y2 = ys[j], ys[j + 1]
                vfree[i][j] = not any(b < y2 and y1 < d for b, d in colm)
    borders_h, borders_v = [], []   # 枠の線（その上を走ると見分けにくい）
    for f in lay["frames"]:
        if "w" in f:
            borders_h += [(f["y"], f["x"], f["x"] + f["w"]), (f["y"] + f["h"], f["x"], f["x"] + f["w"])]
            borders_v += [(f["x"], f["y"], f["y"] + f["h"]), (f["x"] + f["w"], f["y"], f["y"] + f["h"])]

    def on_border_h(j, i) -> bool:
        yv, x1, x2 = ys[j], xs[i], xs[i + 1]
        return any(abs(yv - by_) < mg * 0.6 and x1 < bx2 and bx1 < x2 for by_, bx1, bx2 in borders_h)

    def on_border_v(i, j) -> bool:
        xv, y1, y2 = xs[i], ys[j], ys[j + 1]
        return any(abs(xv - bx) < mg * 0.6 and y1 < by2 and by1 < y2 for bx, by1, by2 in borders_v)

    hb = [[on_border_h(j, i) if i < nx - 1 else False for j in range(ny)] for i in range(nx)]
    vb = [[on_border_v(i, j) if j < ny - 1 else False for j in range(ny)] for i in range(nx)]
    moves = []
    for i in range(nx):
        for j in range(ny):
            n, to = i * ny + j, []
            if i < nx - 1 and hfree[i][j]:
                to.append((0, n + ny, n, xs[i + 1] - xs[i], hb[i][j]))
            if i and hfree[i - 1][j]:
                to.append((1, n - ny, n - ny, xs[i] - xs[i - 1], hb[i - 1][j]))
            if j < ny - 1 and vfree[i][j]:
                to.append((2, n + 1, n, ys[j + 1] - ys[j], vb[i][j]))
            if j and vfree[i][j - 1]:
                to.append((3, n - 1, n - 1, ys[j] - ys[j - 1], vb[i][j - 1]))
            moves.append(to)
    sp = _gap(lay)
    return {"xs": xs, "ys": ys, "ok": ok, "moves": moves, "ports": ports, "face": face,
            "near_y": [[q for q in range(ny) if q != j and abs(ys[q] - ys[j]) < sp] for j in range(ny)],
            "near_x": [[q for q in range(nx) if q != i and abs(xs[q] - xs[i]) < sp] for i in range(nx)]}


def _route_order(lay: dict, order: list[dict], margin: float | None = None, grid: dict | None = None) -> list[dict]:
    """order の順に 1 本ずつ道を引く（先に引いた線を、後の線が避ける）。grid は _grid の答え（無ければここで作る）。"""
    grid = grid or _grid(lay, order, margin)
    xs, ys, ok, moves, ports, face, near_y, near_x = (grid[k] for k in ("xs", "ys", "ok", "moves", "ports", "face", "near_y", "near_x"))
    ny = len(ys)
    # 点か辺の番号 → そこを使う線（無い所は空の組。ほとんどが空なので、辞書を引くより速い）
    occ_hpt, occ_vpt = [()] * len(moves), [()] * len(moves)   # 格子の点を横に通る線・縦に通る線
    occ_he, occ_ve = [()] * len(moves), [()] * len(moves)     # 横の辺・縦の辺を使う線
    occ_hn, occ_vn = [()] * len(moves), [()] * len(moves)     # 辺のすぐ隣（間が _gap 未満）の辺を使う線（並んで走ると見分けにくい）

    def penalty(f, step, same, near, across) -> float:
        """辺 1 つの罰。same = 同じ辺を走る線（交わってはいけない線は重い罰、合わさってよい線も長さに応じた罰。束にしない）・
        near = すぐ隣を並んで走る線（長さに応じた軽い罰。残りは nudge で離す）・across = 先の点を横切る線。"""
        return (sum(OVERLAP if not compatible(g_, f) else SHARE + step * SHARE_K for g_ in same)
                + len(near) * 0.5 * (SHARE + step * SHARE_K) + CROSS * sum(1 for g_ in across if not compatible(g_, f)))

    def near_idx(arr, v):
        k = bisect.bisect_left(arr, v)
        c = [q for q in (k - 1, k) if 0 <= q < len(arr)]
        q = min(c, key=lambda q: abs(arr[q] - v)) if c else None
        return q if q is not None and abs(arr[q] - v) <= 0.6 else None

    def snap(port, stub, d):
        """口の先の点を格子の点に合わせる（格子の値は 0.5 以内の近い値をまとめるので、ずれた分だけ口を辺に沿って動かす）。"""
        i, j = near_idx(xs, stub[0]), near_idx(ys, stub[1])
        if i is None or j is None or not ok[i][j]:
            return None
        return i * ny + j, ((port[0], ys[j]) if d in (0, 1) else (xs[i], port[1]))

    push, pop = heapq.heappush, heapq.heappop
    used_port: dict[tuple, int] = {}   # 使った口（同じ口から出る・入る線は、出口の短い線分を共有して重なる）

    out = []
    for f in order:
        starts = []
        fa, fb = face.get(f["id"], (None, None))
        for port, stub, d, off in ports.get(f["from"], []) + ([fa] if fa else []):
            g_ = snap(port, stub, d)
            if g_:
                starts.append((off + SHARE * used_port.get(_pk(g_[1]), 0), g_[0], d, g_[1]))
        goals: dict[int, list] = {}
        for port, stub, d, off in ports.get(f["to"], []) + ([fb] if fb else []):
            g_ = snap(port, stub, d)
            if g_:
                goals.setdefault(g_[0], []).append((d ^ 1, off + SHARE * used_port.get(_pk(g_[1]), 0), g_[1]))
        dist = [1e18] * (len(moves) * 4)   # 点と向き（点 * 4 + 向き）→ そこまでの長さと罰
        prev: dict[int, tuple | int] = {}
        gx = [[abs(x - xs[n // ny]) for n in goals] for x in xs]
        gy = [[abs(y - ys[n % ny]) for n in goals] for y in ys]
        left: list = [None] * len(moves)

        def hval(n) -> float:   # 残りの道の長さの下限（A*。罰は長さに足すだけなので、最短の道は変わらない）
            v = left[n]
            if v is None:
                v = left[n] = min(map(operator.add, gx[n // ny], gy[n % ny]), default=0.0)
            return v

        pq = []
        for off, n, d, port in starts:
            st = n * 4 + d
            if off < dist[st]:
                dist[st] = off
                prev[st] = ("start", port)
                pq.append((off + hval(n), off, st))
        heapq.heapify(pq)
        best, best_cost, best_goal = None, 1e18, None
        while pq:
            low, c, st = pop(pq)
            if low >= best_cost:   # 残りはどれも、見つけた道より短くならない
                break
            if c > dist[st]:
                continue
            n, d = divmod(st, 4)
            for inward, off, port in goals.get(n, ()):
                tot = c + off + (BEND if inward != d else 0)
                if tot < best_cost:
                    best_cost, best, best_goal = tot, st, port
            for nd, to, edge, step, border in moves[n]:
                if nd == d ^ 1:
                    continue   # 引き返さない
                ns = to * 4 + nd
                nc = c + step
                if nc >= dist[ns]:   # 罰は足すだけなので、ここで負けていれば短くならない
                    continue
                if nd < 2:
                    same, near, across = occ_he[edge], occ_hn[edge], occ_vpt[to]
                else:
                    same, near, across = occ_ve[edge], occ_vn[edge], occ_hpt[to]
                pen = penalty(f, step, same, near, across) if same or near or across else 0.0
                nc = nc + (pen + (BORDER if border else 0)) + (BEND if nd != d else 0)
                if nc < dist[ns]:
                    dist[ns] = nc
                    prev[ns] = st
                    low = left[to]
                    push(pq, (nc + (hval(to) if low is None else low), nc, ns))
        if best is None:
            out.append({"flow": f, "pts": [], "cost": None})
            continue
        cells, st = [], best
        while True:
            cells.append(divmod(st // 4, ny))
            p = prev[st]
            if isinstance(p, tuple):
                start_port = p[1]
                break
            st = p
        cells.reverse()
        pts = [start_port] + [(xs[i], ys[j]) for i, j in cells] + [best_goal]
        for p_ in (start_port, best_goal):
            used_port[_pk(p_)] = used_port.get(_pk(p_), 0) + 1
        for (i1, j1), (i2, j2) in zip(cells, cells[1:]):
            if j1 == j2:
                i = min(i1, i2)
                occ_he[i * ny + j1] += (f,)
                for q in near_y[j1]:
                    occ_hn[i * ny + q] += (f,)
                for ii in (i1, i2):
                    occ_hpt[ii * ny + j1] += (f,)
            else:
                j = min(j1, j2)
                occ_ve[i1 * ny + j] += (f,)
                for q in near_x[i1]:
                    occ_vn[q * ny + j] += (f,)
                for jj in (j1, j2):
                    occ_vpt[i1 * ny + jj] += (f,)
        out.append({"flow": f, "pts": simplify(pts), "cost": best_cost})
    return out


def _xing(s1, s2) -> bool:
    """直角の線分どうしが、どちらの端でもない所で十字に交わるか。"""
    (a, b), (c, d) = s1, s2
    h1, h2 = abs(a[1] - b[1]) < 1e-6, abs(c[1] - d[1]) < 1e-6
    if h1 == h2:
        return False
    hs, vs = ((a, b), (c, d)) if h1 else ((c, d), (a, b))
    hy, hx1, hx2 = hs[0][1], min(hs[0][0], hs[1][0]), max(hs[0][0], hs[1][0])
    vx, vy1, vy2 = vs[0][0], min(vs[0][1], vs[1][1]), max(vs[0][1], vs[1][1])
    return hx1 + 0.5 < vx < hx2 - 0.5 and vy1 + 0.5 < hy < vy2 - 0.5


def nudge(lay: dict, routes: list[dict], sp: float | None = None) -> list[dict]:
    """重なって走る線・間の近すぎる線・枠の線に沿う線を、間（_gap）を取って並べ直す。線分をその向きと直角にずらす
    （両端の曲がり角もいっしょに動く。端の線分なら口が箱の辺に沿って動く）。ずらす組ごとに並べる順と寄せる側を試し、
    箱・札・見出しを通らず、交わりが増えないものの中で、近すぎる組の少ないものを採る。"""
    sp = sp or _gap(lay)
    near = sp * 0.8
    rs = [dict(r, pts=list(r["pts"])) for r in routes]
    bx = {b["id"]: _outline(b) for b in lay["boxes"]}
    rects = [(b["x"], b["y"], b["w"], b["h"]) for b in bx.values()]
    cl = max(1.0, sp * 0.5)   # 箱・札・見出しからの間（ずらして箱に寄りすぎない）
    others = [(o[0] - cl, o[1] - cl, o[2] + 2 * cl, o[3] + 2 * cl, o[4]) for o in lay["obstacles"]]
    bds = [b for _, b in _borders(lay)]

    def seg_items():
        out = []
        for ri, r in enumerate(rs):
            for si, (p_, q_) in enumerate(segments(r["pts"])):
                h = abs(p_[1] - q_[1]) < 1e-6
                if abs(p_[0] - q_[0]) < 1e-6 and h:
                    continue
                lo, hi = sorted((p_[0], q_[0]) if h else (p_[1], q_[1]))
                out.append((ri, si, h, p_[1] if h else p_[0], lo, hi))
        for p_, q_ in bds:
            h = abs(p_[1] - q_[1]) < 1e-6
            lo, hi = sorted((p_[0], q_[0]) if h else (p_[1], q_[1]))
            out.append((-1, -1, h, p_[1] if h else p_[0], lo, hi))
        return out

    def valid(ri, pts) -> bool:
        f = rs[ri]["flow"]
        if len(pts) < 2:
            return True
        for idx, bid in ((0, f["from"]), (len(pts) - 1, f["to"])):   # 口は箱の辺の上（角から 2 以上離す）
            b = bx.get(bid)
            if not b:
                continue
            x_, y_ = pts[idx]
            on_v = abs(x_ - b["x"]) < 0.6 or abs(x_ - b["x"] - b["w"]) < 0.6
            on_h = abs(y_ - b["y"]) < 0.6 or abs(y_ - b["y"] - b["h"]) < 0.6
            if not ((on_v and b["y"] + 2 < y_ < b["y"] + b["h"] - 2) or (on_h and b["x"] + 2 < x_ < b["x"] + b["w"] - 2)):
                return False
        for x_, y_ in pts[1:-1]:   # 曲がり角は箱の中・箱の線の上に置かない
            if any(r_[0] - 2 < x_ < r_[0] + r_[2] + 2 and r_[1] - 2 < y_ < r_[1] + r_[3] + 2 for r_ in rects):
                return False
        for sg in segments(pts):
            if any(_seg_hits_rect(sg, r_) for r_ in rects):
                return False
            if any(o[4] not in (f["from"], f["to"]) and _seg_hits_rect(sg, o[:4]) for o in others):
                return False
        return True

    def bbox(sg):
        return (min(sg[0][0], sg[1][0]) - near, min(sg[0][1], sg[1][1]) - near, max(sg[0][0], sg[1][0]) + near, max(sg[0][1], sg[1][1]) + near)

    def segs_of(pts):
        return [(sg, bbox(sg)) for sg in segments(pts)]

    bd_segs = [(b, bbox(b)) for b in bds]

    def stats(ri, sg1, cur):
        """ri の線（線分 sg1）とほかの線・枠の線の間: (交わってはいけない交わり, 近すぎる線分の組, 合わさってよい線の交わり)。"""
        f = rs[ri]["flow"]
        x_bad = x_ok = close = 0
        for rj, sg2 in cur.items():
            if rj == ri:
                continue
            n_x = 0
            for a, ba in sg1:
                for b, bb in sg2:
                    if ba[0] > bb[2] or bb[0] > ba[2] or ba[1] > bb[3] or bb[1] > ba[3]:
                        continue
                    if shared_run(a, b, near) > RUN_MIN:   # 線分の組ごとに数える（1 組ずつ離していけるように）
                        close += 1
                    if _xing(a, b):
                        n_x += 1
            if compatible(f, rs[rj]["flow"]):
                x_ok += n_x
            else:
                x_bad += n_x
        close += sum(1 for a, ba in sg1 for b, bb in bd_segs
                     if not (ba[0] > bb[2] or bb[0] > ba[2] or ba[1] > bb[3] or bb[1] > ba[3]) and shared_run(a, b, near) > RUN_MIN)
        return x_bad, close, x_ok

    for _ in range(12):
        items = seg_items()
        parent = list(range(len(items)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i, a in enumerate(items):
            for j in range(i + 1, len(items)):
                b = items[j]
                if a[2] != b[2] or abs(a[3] - b[3]) >= near or (a[0] == b[0] and a[0] < 0) or (a[0] == b[0] and a[0] >= 0):
                    continue
                if min(a[5], b[5]) - max(a[4], b[4]) > RUN_MIN:
                    parent[root(i)] = root(j)
        comps: dict[int, list] = {}
        for i, it in enumerate(items):
            comps.setdefault(root(i), []).append(it)
        groups = [c for c in comps.values() if len(c) >= 2 and any(it[0] >= 0 for it in c)]
        if not groups:
            break
        moved = False
        for comp in sorted(groups, key=len, reverse=True):
            mov = [it for it in comp if it[0] >= 0]
            fx = sorted(it[3] for it in comp if it[0] < 0)
            k = len(mov)
            cur = {ri: r["pts"] for ri, r in enumerate(rs) if r["pts"]}
            cur_s = {ri: segs_of(ps) for ri, ps in cur.items()}
            aff = sorted({it[0] for it in mov})

            def total(pts_by):
                cc = {**cur_s, **{ri: segs_of(ps) for ri, ps in pts_by.items()}}
                tot = [0, 0, 0]
                for ri in aff:
                    for t_, v in zip(range(3), stats(ri, cc[ri], cc)):
                        tot[t_] += v
                return tuple(tot)

            base = total({})
            if fx:
                slot_sets = [[fx[0] - sp * (j + 1) for j in range(a)][::-1] + [fx[-1] + sp * (j + 1) for j in range(k - a)] for a in range(k + 1)]
            else:
                mid = sum(it[3] for it in mov) / k
                slot_sets = [[mid + (i - (k - 1) / 2) * sp + sh for i in range(k)] for sh in (0.0, sp / 2, -sp / 2, sp, -sp)]
            by_now = sorted(mov, key=lambda it: it[3])
            if k <= 4:
                import itertools
                orders = list(itertools.permutations(by_now))
            else:
                orders = [tuple(by_now), tuple(reversed(by_now))]
            best = None
            for slots in slot_sets:
                for od in orders:
                    new: dict[int, list] = {}
                    disp = 0.0
                    for it, t in zip(od, slots):
                        ri, si, h = it[0], it[1], it[2]
                        ps = new.setdefault(ri, list(cur[ri]))
                        for q in (si, si + 1):
                            ps[q] = (ps[q][0], t) if h else (t, ps[q][1])
                        disp += abs(t - it[3])
                    if not all(valid(ri, ps) for ri, ps in new.items()):
                        continue
                    sc = total(new)
                    key = (sc[0] > base[0], sc[1], sc[0], sc[2], disp)
                    if best is None or key < best[0]:
                        best = (key, new)
            if best and best[0][0] is False and (best[0][1], best[0][2], best[0][3]) < (base[1], base[0], base[2]):
                for ri, ps in best[1].items():
                    rs[ri]["pts"] = simplify(ps)
                moved = True
                break   # 線分の並びが変わったので、組を作り直す
        if not moved:
            break
    return rs


def _outline(b: dict) -> dict:
    """箱の外形（重ねた箱は後ろの箱まで含む）。"""
    sh = STACK if b.get("stack") else 0.0
    return dict(b, w=b["w"] + sh, h=b["h"] + sh)


def _pk(p) -> tuple:
    return (round(p[0], 1), round(p[1], 1))


def simplify(pts: list[tuple]) -> list[tuple]:
    """同じ向きに続く点を除く。"""
    out: list[tuple] = []
    for p in pts:
        if out and abs(out[-1][0] - p[0]) < 1e-6 and abs(out[-1][1] - p[1]) < 1e-6:
            continue
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if (abs(a[0] - b[0]) < 1e-6 and abs(b[0] - p[0]) < 1e-6) or (abs(a[1] - b[1]) < 1e-6 and abs(b[1] - p[1]) < 1e-6):
                out[-1] = p
                continue
        out.append(p)
    return out


def segments(pts) -> list[tuple]:
    return list(zip(pts, pts[1:]))


def _seg_hits_rect(seg, r, tol=0.0) -> bool:
    """直角の線分が矩形 (x, y, w, h) の内側を通るか（辺に触れるだけは数えない）。"""
    (x1, y1), (x2, y2) = seg
    rx, ry, rw, rh = r[0] + tol, r[1] + tol, r[2] - 2 * tol, r[3] - 2 * tol
    if abs(y1 - y2) < 1e-6:
        return ry < y1 < ry + rh and min(x1, x2) < rx + rw and rx < max(x1, x2)
    return rx < x1 < rx + rw and min(y1, y2) < ry + rh and ry < max(y1, y2)


def _seg_cross(s1, s2) -> bool:
    """直角の線分どうしが端以外で交わるか・重なって走るか。"""
    (a, b), (c, d) = s1, s2
    h1, h2 = abs(a[1] - b[1]) < 1e-6, abs(c[1] - d[1]) < 1e-6
    if h1 and h2:
        return abs(a[1] - c[1]) < 0.5 and min(max(a[0], b[0]), max(c[0], d[0])) - max(min(a[0], b[0]), min(c[0], d[0])) > 2
    if not h1 and not h2:
        return abs(a[0] - c[0]) < 0.5 and min(max(a[1], b[1]), max(c[1], d[1])) - max(min(a[1], b[1]), min(c[1], d[1])) > 2
    hs, vs = ((a, b), (c, d)) if h1 else ((c, d), (a, b))
    hy, hx1, hx2 = hs[0][1], min(hs[0][0], hs[1][0]), max(hs[0][0], hs[1][0])
    vx, vy1, vy2 = vs[0][0], min(vs[0][1], vs[1][1]), max(vs[0][1], vs[1][1])
    return hx1 < vx < hx2 and vy1 < hy < vy2


def shared_run(s1, s2, near: float = 0.5) -> float:
    """同じ向きの線分どうしが、間 near 未満で並んで走る長さ（同じ線分を共有する長さ）。向きが違えば 0。"""
    (a, b), (c, d) = s1, s2
    h1, h2 = abs(a[1] - b[1]) < 1e-6, abs(c[1] - d[1]) < 1e-6
    if h1 != h2 or (h1 and abs(a[0] - b[0]) < 1e-6) or (not h1 and abs(a[1] - b[1]) < 1e-6):
        return 0.0
    k, o = (1, 0) if h1 else (0, 1)   # k: 線分の位置の軸、o: 線分が伸びる軸
    if abs(a[k] - c[k]) >= near:
        return 0.0
    return max(0.0, min(max(a[o], b[o]), max(c[o], d[o])) - max(min(a[o], b[o]), min(c[o], d[o])))


def overlaps(routes: list[dict], run_min: float = RUN_MIN, near: float = RUN_NEAR) -> list[tuple]:
    """線どうしが重なって走る組（間 near 未満で並び、同じ線分を run_min を超えて共有する。同じ所から出る・入る線どうしも数える）。"""
    out = []
    for i, r1 in enumerate(routes):
        for r2 in routes[i + 1:]:
            if any(shared_run(s1, s2, near) > run_min for s1 in segments(r1["pts"]) for s2 in segments(r2["pts"])):
                out.append((r1["flow"]["id"], r2["flow"]["id"]))
    return out


def border_runs(lay: dict, routes: list[dict], near: float | None = None) -> list[tuple]:
    """線が枠の線（アカウント・地域・VPC・ゾーン・サブネット）の上を沿って走る所（間 near 未満で RUN_MIN を超えて並ぶ）。"""
    near = near if near is not None else _gap(lay) * 0.6
    out = []
    bs = _borders(lay)
    for r in routes:
        for s_ in segments(r["pts"]):
            for kind, b in bs:
                if shared_run(s_, b, near) > RUN_MIN * 2:
                    out.append((r["flow"]["id"], kind))
                    break
    return out


def _gap(lay: dict) -> float:
    return max(5.0, lay["pt"] * GAP_K)


def _borders(lay: dict) -> list[tuple]:
    out = []
    for f in lay["frames"]:
        if "w" in f:
            x, y, w, h = f["x"], f["y"], f["w"], f["h"]
            out += [(f["kind"], ((x, y), (x + w, y))), (f["kind"], ((x, y + h), (x + w, y + h))),
                    (f["kind"], ((x, y), (x, y + h))), (f["kind"], ((x + w, y), (x + w, y + h)))]
    return out


def problems(lay: dict, routes: list[dict], labels: list[dict] | None = None) -> dict:
    """崩れの数: 線が箱を通る（端の箱を除く）・線どうしの交わり（合わさってよい線を除く）・線どうしが重なって走る（すべての線）・
    線の名前が線や箱に重なる・道が無い。border（線が枠の線に沿う）は崩れに数えず、置き方を比べるときに使う。"""
    out = {"through": [], "cross": [], "overlap": overlaps(routes), "border": border_runs(lay, routes), "label": [], "unrouted": []}
    for r in routes:
        f = r["flow"]
        if not r["pts"]:
            out["unrouted"].append(f["id"])
            continue
        for s in segments(r["pts"]):
            for b in lay["boxes"]:
                if b["id"] in (f["from"], f["to"]):
                    continue
                if _seg_hits_rect(s, (b["x"], b["y"], b["w"], b["h"]), tol=0.5):
                    out["through"].append((f["id"], b["id"]))
    for i, r1 in enumerate(routes):
        for r2 in routes[i + 1:]:
            if compatible(r1["flow"], r2["flow"]):
                continue
            if any(_seg_cross(s1, s2) for s1 in segments(r1["pts"]) for s2 in segments(r2["pts"])):
                out["cross"].append((r1["flow"]["id"], r2["flow"]["id"]))
    for lb in labels or []:
        rect = (lb["x"], lb["y"], lb["w"], lb["h"])
        for r in routes:
            if any(_seg_hits_rect(s, rect, tol=0.2) for s in segments(r["pts"])):
                out["label"].append((lb["flow"], r["flow"]["id"]))
        for b in lay["boxes"]:
            if _overlap(rect, (b["x"], b["y"], b["w"], b["h"])):
                out["label"].append((lb["flow"], b["id"]))
    return out


def _overlap(a, b, gap=0.0) -> bool:
    return a[0] < b[0] + b[2] + gap and b[0] < a[0] + a[2] + gap and a[1] < b[1] + b[3] + gap and b[1] < a[1] + a[3] + gap


def place_labels(lay: dict, routes: list[dict], *, textw, size: float) -> tuple[list[dict], list[dict]]:
    """線の名前を、線・箱・枠の見出し・枠の線・ほかの名前に重ならない所へ置く。返す: (置いた名前, 置けなかった流れ)。"""
    lh = size * 1.3 + 3
    segs_all = [s for r in routes for s in segments(r["pts"])]
    borders = []
    for f in lay["frames"]:
        if "w" in f:
            x, y, w, h = f["x"], f["y"], f["w"], f["h"]
            borders += [((x, y), (x + w, y)), ((x, y + h), (x + w, y + h)), ((x, y), (x, y + h)), ((x + w, y), (x + w, y + h))]
    solid = [(o[0], o[1], o[2], o[3]) for o in lay["obstacles"]]
    placed: list[dict] = []
    todo = [r for r in routes if r["flow"].get("label") and r["pts"]]
    on_line = bool(lay.get("numbered"))
    # 1 回目は枠の線にもかからない所だけ。2 回目は、置けなかった線について枠の線（区画の線）にかかる所も許す
    # （名前は地の色で塗るので、区画の線の上でも読める。経路の線・箱・見出し・ほかの名前には重ねない）
    for allow_border in (False, True):
        rest = []
        for r in todo:
            got = _place_one(r, lay, textw, size, lh, segs_all, [] if allow_border else borders, solid, placed)
            if got:
                got["on_border"] = allow_border
                placed.append(got)
            else:
                rest.append(r)
        todo = rest
    if on_line:   # 番号は短いので、横に置けない線は線の上に置く（地の色で塗る。ほかの線・箱・名前には重ねない）
        rest = []
        for r in todo:
            got = _place_on(r, lay, textw, size, lh, routes, solid, placed)
            if got:
                placed.append(got)
            else:
                rest.append(r)
        todo = rest
    return placed, [r["flow"] for r in todo]


def _place_on(r: dict, lay: dict, textw, size: float, lh: float, routes, solid, placed) -> dict | None:
    """番号を自分の線の上に置く場所（線分の中ほどから）。見つからなければ None。"""
    f = r["flow"]
    lw = textw(f["label"], size) + 4
    others = [s for o in routes if o is not r for s in segments(o["pts"])]
    for side, ((x1, y1), (x2, y2)) in [(k, sg) for k in (0, -1, 1) for sg in segments(r["pts"])]:   # 線の真上 → 少し横へ
        for fr in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.12, 0.88):
            flat = abs(y1 - y2) < 1e-6
            rect = (x1 + (x2 - x1) * fr - lw / 2 + (0 if flat else side * (lw / 2 - 2)),
                    y1 + (y2 - y1) * fr - lh / 2 + (side * (lh / 2 - 2) if flat else 0), lw, lh)
            if rect[0] < 0 or rect[1] < 0 or rect[0] + lw > lay["w"] or rect[1] + lh > lay["h"]:
                continue
            if any(_seg_hits_rect(s_, rect) for s_ in others):
                continue
            if any(_overlap(rect, o, 1.0) for o in solid) or any(_overlap(rect, (p["x"], p["y"], p["w"], p["h"]), 1) for p in placed):
                continue
            return {"flow": f["id"], "x": rect[0], "y": rect[1], "w": lw, "h": lh, "text": f["label"], "short": False,
                    "on": f"{f['from']}→{f['to']}", "on_border": False}
    return None


def _place_one(r: dict, lay: dict, textw, size: float, lh: float, segs_all, borders, solid, placed) -> dict | None:
    """1 本の線の名前の置き場所を探す（名前 → 入らなければ ID）。見つからなければ None。"""
    f = r["flow"]
    for text in dict.fromkeys([f["label"], f["id"]]):
        if not text or text.startswith("#"):
            continue
        lw = textw(text, size) + 8
        cands = []
        sgs = segments(r["pts"])
        order = list(reversed(range(len(sgs))))
        order = order[:2] + [0] + [i for i in order[2:] if i != 0]   # 矢印の先の近く → 元の近く → ほか
        for sg in [sgs[i] for i in dict.fromkeys(order)]:
            (x1, y1), (x2, y2) = sg
            if abs(x2 - x1) + abs(y2 - y1) < 12:
                continue
            for fr in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.12, 0.88):
                cx, cy = x1 + (x2 - x1) * fr, y1 + (y2 - y1) * fr
                if abs(y1 - y2) < 1e-6:
                    cands += [(cx - lw / 2, cy - lh - 2.5), (cx - lw / 2, cy + 2.5)]
                else:
                    cands += [(cx + 3, cy - lh / 2), (cx - 3 - lw, cy - lh / 2)]
        for (lx, ly) in cands:
            rect = (lx, ly, lw, lh)
            if lx < 0 or ly < 0 or lx + lw > lay["w"] or ly + lh > lay["h"]:
                continue
            if any(_seg_hits_rect(s_, (lx - 1, ly - 1, lw + 2, lh + 2)) for s_ in segs_all + borders):
                continue
            if any(_overlap(rect, o, 1.5) for o in solid) or any(_overlap(rect, (p["x"], p["y"], p["w"], p["h"]), 2) for p in placed):
                continue
            return {"flow": f["id"], "x": lx, "y": ly, "w": lw, "h": lh, "text": text, "short": text != f["label"]}
    return None


def build(m: dict, *, W: float, pts: list[float], room: float | None, measure, textw, icons: bool = True,
          words_ok: bool = False) -> dict:
    """置き方を選んで線と線の名前まで決める。
    置き方の候補: 地域のサービスを VPC の下に並べるか右に 1〜2 列で置くか × 箱が 2 つ以上のサブネットを 2 列にするか。
    スライド（room あり）: 字を大きい順に試し、高さ room に入る置き方がある最初の字で、入る置き方をすべて線まで引いて比べる。
    どれも入らなければ、ゾーンの帯を 1 つにまとめ（すべてのゾーンに置く要素は重ねた箱）、それでも入らなければ箱の「していること」を
    外して同じことをする（詳しい版は最初から外す）。
    HTML（room なし）: いちばん大きい字で、地域のサービスを下に置く 2 つの置き方を比べる。
    比べ方: 箱を通る線・引けない線・重なって走る線 → 線の交わり → 語の途中で折れる箱（words_ok のとき）→ 枠の線に沿う線 →
    名前も ID も置けない線 → ID だけの線 → 大きい字 → 高さ の順。
    入る置き方にこれら（枠の線に沿う線より前のもの）が残れば、字を 0.5pt ずつ 2 段まで下げた置き方も比べ、
    それでも残れば次の縮め方の置き方も比べる。
    返す: {lay, routes, labels, dropped, problems, fit}。"""
    n_r = sum(1 for n in m["nodes"] if n["area"] == "regional")
    arr = [(0, False), (0, True)] + ([(k, sp) for k in (1, 2) if k <= n_r for sp in (False, True)] if room is not None and n_r else [])
    best, smallest, extra = None, None, 0

    def judge(lay):
        nonlocal best
        routes = route_all(lay, m["flows"])
        labels, dropped = place_labels(lay, routes, textw=textw, size=lay["ipt"])
        pr = problems(lay, routes, labels)
        pr["words"] = broken_words(lay, measure) if words_ok else []
        key = (len(pr["through"]) + len(pr["unrouted"]) + len(pr["overlap"]), len(pr["cross"]), len(pr["words"]), len(pr["border"]),
               len(dropped), sum(1 for lb in labels if lb["short"]), -lay["pt"], lay["h"])
        if best is None or key < best[0]:
            best = (key, {"lay": lay, "routes": routes, "labels": labels, "dropped": dropped, "problems": pr,
                          "fit": room is None or lay["h"] <= room})

    # 縮め方の順: そのまま → ゾーンの帯をまとめる → 「していること」を外す → 両方（詳しい版は最初から外す。方針書の図にある）
    steps = [(True, False), (True, True)] if m["detail"] else [(False, False), (False, True), (True, False), (True, True)]
    if len(m["zones"]) < 2 or room is None:
        steps = [x for x in steps if not x[1]]
    for compact, zm in steps:
        hit = False   # この縮め方で高さに入る置き方があったか
        for p in pts:
            lays = [layout(m, W=W, pt=p, measure=measure, textw=textw, icons=icons, compact=compact, rcols=k, split=sp, zmerge=zm,
                           words_ok=words_ok) for k, sp in arr]
            lays = [x for x in lays if x["w"] <= W + 0.5]
            for x in lays:
                if smallest is None or x["h"] < smallest["h"]:
                    smallest = x
            for x in lays:
                if room is None or x["h"] <= room:
                    judge(x)
                    hit = True
            # 箱を通る線・重なる線・線の交わり・語の途中の折れが残れば、字を 0.5pt 下げた置き方も 2 段まで比べる（交わりは P5 の警告になる）
            if best and (best[0][:3] == (0, 0, 0) or extra >= 2):
                break
            if hit:
                extra += 1
        if best and best[0][:3] == (0, 0, 0):
            break
        extra = 0   # 残れば、次の縮め方（ゾーンの帯をまとめる・「していること」を外す）の置き方も比べる（比べ方は同じ。決めの順は judge）
    if best is None:
        judge(smallest)
    return best[1]


NOTE_LIST_MAX = 4   # 番号を置けなかった線を、名前で並べる上限


def slide_notes_of(res: dict, m: dict) -> list[str]:
    """スライドの図の下の注記。図に重ならないよう短く（線の名前の一覧は並べない。次の頁の表にある）。"""
    out = []
    if res["dropped"]:
        if m.get("numbered") and len(res["dropped"]) <= NOTE_LIST_MAX:   # 多いと注記が図に重なるので、数だけにする
            by = {n["id"]: n["name"] for n in m["nodes"]}
            out.append("番号を置けなかった線: " + "、".join(f"{f['label']}（{by.get(f['from'])} → {by.get(f['to'])}）" for f in res["dropped"]))
        else:
            out.append(f"{'番号' if m.get('numbered') else '名前'}を置けなかった線が {len(res['dropped'])} 本ある。通信の表で確かめる。")
    if res["problems"]["unrouted"]:
        out.append("線を引けなかった流れ: " + "・".join(res["problems"]["unrouted"]))
    if m["guessed"]:
        out.append("推したもの（原本に無い）: " + "。".join(m["guessed"]))
    return out


def notes_of(res: dict, m: dict) -> list[str]:
    out = []
    if res["lay"]["compact"] and not m["detail"]:
        out.append("図に入らないため、箱から「していること」を外した（下の構成の要素の表にある）")
    if any(lb.get("short") for lb in res["labels"]):   # どの線かは図の上の ID で分かるので、ID を並べ直さない
        out.append("名前が入らない線には通信の流れの ID を置いた（何をやり取りするかは通信の流れの表）")
    if res["dropped"]:
        nm = {n["id"]: n["name"] for n in m["nodes"]}
        out.append("名前も ID も置けなかった線: " + "。".join(f"{nm.get(f['from'], f['from'])} → {nm.get(f['to'], f['to'])}（{f['id']}）"
                                                    for f in res["dropped"]))
    un = res["problems"]["unrouted"]
    if un:
        out.append("線を引けなかった流れ: " + "・".join(un))
    if m["guessed"]:
        out.append("推したもの（原本に無い）: " + "。".join(m["guessed"]))
    return out


def legend_text(m: dict, zmerge: bool = False) -> str:
    if m.get("numbered"):   # 図だけの頁（番号の読み方は冒頭の文。ここはゾーンの描き方だけ）
        if len(m["zones"]) <= 1:
            return ""
        return "重ねた箱は、すべてのゾーンに置く要素である。" if zmerge else f"{m['zones'][1]}の帯は、複数のゾーンに置く要素の写しである。"
    t = "箱の左上はサービスのアイコン、右上は ID（表の ID と同じ）。矢印は通信の向き、線の名前は何をやり取りするか"
    if m["detail"]:
        t = ("箱の左上はサービスのアイコン、右上は ID。矢印は通信の向き、線の名前は通信の許可の ID とポート。箱の下の行は大きさと台数"
             "（していることはインフラ方針書の構成図）")
    if len(m["zones"]) > 1 and zmerge:
        t += f"。重ねた箱はすべてのゾーンに置く要素（重ねていない箱は{m['zones'][0]}だけ）"
    elif len(m["zones"]) > 1:
        t += f"。{m['zones'][1]}の帯は、複数のゾーンに置く要素の写し"
    return t + "。"


# ---------------------------------------------------------------- HTML（SVG）
def _data(data: dict, of):
    pol = data.get("infra-policy") if isinstance(data.get("infra-policy"), dict) else {}
    des = data.get("infra-design") if isinstance(data.get("infra-design"), dict) and of == "design" else None
    return pol, des


def _is_id(t: str) -> bool:
    return bool(id_shapes.NUMBERED_RE.fullmatch(t or ""))


def _html_textw(t: str, size: float) -> float:
    """HTML の字の幅。ID はそのまま描く（DG.text は ID を名前に言い換えるので、ID は言い換えない幅で測る）。"""
    import diagrams as DG
    return DG._tw(t, size) if _is_id(t) else DG.text_w(t, size)


def fig_cloud(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    import diagrams as DG
    with DG.same_line_count():   # 箱の高さが変わると線の引き方が変わり、「していること」を外す置き方が選ばれる
        return _fig_cloud(data, doc_id=doc_id, of=of, purpose=purpose, detail=detail)


def _fig_cloud(data: dict, *, doc_id: str, of, purpose, detail) -> str:
    import diagrams as DG
    pol, des = _data(data, of)
    m = model(pol, des)
    if not m:
        return DG.missing("クラウドの構成図", "インフラ方針にクラウドの構成（構成の要素 components と通信の流れ flows）が無い")
    W = 980.0
    res = build(m, W=W, pts=[12.0], room=None, measure=lambda t, w, s: DG.text_h(t, w, s), textw=_html_textw)
    lay = res["lay"]
    f = DG.Fig("cloud", doc_id)
    ics = DG.icons()
    groups = ics.get("groups") or {}
    IS = lay["icon"]
    for fr in lay["frames"]:
        x, y, w, h = fr["x"], fr["y"], fr["w"], fr["h"]
        if fr["kind"] == "cloud":
            f.add(DG.rect(x, y, w, h, fill="none", stroke=DG.T, sw=1.4, rx=4))
        elif fr["kind"] == "region":
            f.add(DG.rect(x, y, w, h, fill="none", stroke=DG.AC, sw=1.2, rx=4, dash=True))
        elif fr["kind"] == "vpc":
            f.add(DG.rect(x, y, w, h, fill="none", stroke=DG.AC, sw=1.4, rx=4))
        elif fr["kind"] == "zone":
            f.add(DG.rect(x, y, w, h, fill="none", stroke=DG.M, sw=1.0, rx=4, dash=True))
        elif fr["kind"] == "subnet":
            f.add(DG.rect(x, y, w, h, fill=DG.BG2 if fr["area"] == "public" else DG.SYSF, stroke=DG.BD, sw=1.0, rx=3))
    for fr in lay["frames"]:   # 枠の札（枠の上の線にまたがる。地の色で線を隠す）
        if fr.get("lab"):
            lx, ly, lw, lh = fr["lab"]
            f.add(DG.rect(lx, ly, lw, lh, fill=DG.BG, stroke=DG.BG, sw=0.5, rx=2))
            gk = {"cloud": "aws_cloud", "region": "region", "vpc": "vpc"}.get(fr["kind"])
            lx += 4
            if m["aws"] and gk and groups.get(gk):
                f.add(DG.icon_svg({"file": groups[gk], "name": fr["label"]}, lx, ly + (lh - IS * 0.7) / 2, IS * 0.7))
                lx += IS * 0.7 + 4
            f.text(lx, ly + (lh - lay["spt"] * 1.3) / 2, fr["label"], size=lay["spt"], weight=700, fill=DG.T if fr["kind"] != "zone" else DG.M)
    for hd in lay["heads"]:
        top = hd["y"]
        for k, t in enumerate(hd["text"].split("\n")):
            top += f.text(hd["x"] + hd["w"] / 2, top, t, size=lay["spt"], weight=700 if k == 0 else 400, fill=DG.T if k == 0 else DG.M,
                          width=hd["w"], anchor="middle")
    pt, spt, ipt, ip, it = lay["pt"], lay["spt"], lay["ipt"], lay["ip"], lay["it"]
    size = {"name": pt, "sub": spt, "id": ipt}
    for b in lay["boxes"]:
        n = b["node"]
        ext = n["area"] in ("user", "external")
        isz = IS if n.get("icon") and not b["copy"] else 0
        fill = DG.EXTF if n["area"] == "external" else DG.BG
        f.add(f'<a href="#id-{DG.esc(n["id"])}">')
        if b.get("stack"):   # すべてのゾーンに置く要素（ゾーンの帯をまとめたとき）: 後ろに重ねた箱
            f.add(DG.rect(b["x"] + STACK, b["y"] + STACK, b["w"], b["h"], fill=fill, stroke=DG.AC, sw=1.0, rx=5))
        f.add(DG.rect(b["x"], b["y"], b["w"], b["h"], fill=fill, stroke=DG.T if ext else DG.AC, sw=1.2, rx=5))
        if b["copy"]:   # 2 つ目からのゾーンの写し: 名前だけ
            f.text(b["x"] + ip, b["y"] + ip, b["lines"][0][1], size=spt, weight=700, fill=DG.M, width=b["w"] - 2 * ip)
            f.add("</a>")
            continue
        nw, head, _, below = box_parts(b["lines"], b["w"], pt, spt, ipt, isz, ip, lambda t, w, z: DG.text_h(t, w, z))
        name = b["lines"][0][1]
        if below:   # アイコンの右では語の途中で折れる名前: アイコンの下に箱の幅いっぱいで
            f.text(b["x"] + ip, b["y"] + it + isz + 2, name, size=pt, weight=700, width=nw)
        else:
            nx = b["x"] + ip + (isz + 4 if isz else 0)
            f.text(nx, b["y"] + it + max(0, (head - DG.text_h(name, nw, pt)) / 2), name, size=pt, weight=700, width=nw)
        top = b["y"] + it + head + 2
        for k, t in b["lines"][1:]:
            if k == "id":   # ID は名前に読み替えない（表の行の ID と同じ字を見せる）
                f.add(f'<text x="{b["x"] + ip:.1f}" y="{top + size[k] * 0.92:.1f}" font-size="{size[k]}" fill="{DG.M}">{DG.esc(t)}</text>')
                top += size[k] * 1.3
            else:
                top += f.text(b["x"] + ip, top, t, size=size[k], fill=DG.M, width=b["w"] - 2 * ip)
        if b.get("tag"):
            tx, ty, tw, th = b["tag"]
            f.add(DG.rect(tx, ty, tw, th, fill=DG.BG, stroke=DG.BD, sw=0.8, rx=2))
            f.add(f'<text x="{tx + tw / 2:.1f}" y="{ty + th / 2 + ipt * 0.36:.1f}" font-size="{ipt}" text-anchor="middle" '
                  f'fill="{DG.M}">{DG.esc(n["id"])}</text>')
        f.add("</a>")
        ic = n.get("icon")
        if isz and ic and ic.get("file"):
            f.add(DG.icon_svg(ic, b["x"] + ip, b["y"] + it, IS))
        elif isz and ic:
            f.add(DG._person(b["x"] + ip + IS / 2, b["y"] + it + IS * 0.62))
    for r in res["routes"]:
        if r["pts"]:
            f.arrow(r["pts"], color=DG.T, marker="aT", sw=1.3)
    for lb in res["labels"]:   # 地の色で塗る（区画の線にかかる名前でも読める）
        f.add(DG.rect(lb["x"] + 2, lb["y"] + 0.5, lb["w"] - 4, lb["h"] - 1, fill=DG.BG, stroke="none", sw=0, rx=2))
        if _is_id(lb["text"]):   # ID は言い換えずに描く
            f.add(f'<text x="{lb["x"] + lb["w"] / 2:.1f}" y="{lb["y"] + 1.5 + lay["ipt"] * 0.92:.1f}" font-size="{lay["ipt"]}" text-anchor="middle" '
                  f'fill="{DG.T}">{DG.esc(lb["text"])}</text>')
        else:
            f.text(lb["x"] + lb["w"] / 2, lb["y"] + 1.5, lb["text"], size=lay["ipt"], fill=DG.T, anchor="middle")
    H = lay["h"] + 10
    f.text(0, H, legend_text(m, lay["zmerge"]), size=10.5, fill=DG.M, width=W)
    H += DG.text_h(legend_text(m, lay["zmerge"]), W, 10.5) + 6
    n_el = sum(1 for b in lay["boxes"] if not b["copy"])
    return f.wrap(max(W, lay["w"]), H, f"クラウドの構成図。要素 {n_el} 個の置き場所と、通信の流れ {len(m['flows'])} 本を示す。",
                  purpose=purpose, detail=detail, notes=notes_of(res, m), fig_id="fig-cloud" + ("-design" if m["detail"] else ""))


# ---------------------------------------------------------------- スライド（tools/render_slides.py の type: cloud_overview）
_PNG: dict = {}


def _png(rel: str):
    """templates/icons の SVG を PNG にする（pymupdf が無ければ None。アイコン無しで描く）。"""
    try:
        import pymupdf
    except ImportError:
        return None
    root = pathlib.Path(__file__).resolve().parent.parent / "templates" / "icons"
    if "dir" not in _PNG:
        _PNG["dir"] = pathlib.Path(tempfile.mkdtemp(prefix="gn-cloud-icons-"))
    out = _PNG["dir"] / (pathlib.Path(rel).stem + ".png")
    if not out.exists():
        try:
            with pdf_guard.guard():
                doc = pymupdf.open(str(root / rel))
                doc[0].get_pixmap(dpi=144, alpha=True).save(str(out))
        except MemoryError:
            raise
        except OSError:
            raise
        except Exception:
            return None
    return out


def slide_build(m: dict, RS, w_emu: int, room_emu: int) -> dict:
    """スライドの配置（pt）。字は箱の字（style.yaml の box）から 0.5pt ずつ 8pt まで下げる。"""
    from pptx.util import Pt
    E = 12700

    def measure(t, wpt, size):   # 幅は 1 割狭く見積もる（LibreOffice・PowerPoint は見積もりより早く折り返すことがある）
        return RS.text_h(t, int(max(wpt * 0.9, 8) * E), size, pad=0) / E

    def textw(t, size):
        return Pt(size) * RS.text_width_em(t) * 1.12 / E + 6

    top = float(RS.SIZES["box"])
    lo = float(getattr(RS, "CLOUD_MIN_PT", MIN_PT))
    pts = [top - 0.5 * k for k in range(int((top - lo) * 2) + 1)]
    return build(m, W=w_emu / E, pts=pts, room=room_emu / E, measure=measure, textw=textw, icons=True, words_ok=True)


def draw_slide(slide, res: dict, m: dict, x0: int, y0: int, RS) -> None:
    """配置を図形にする。箱は「構成:ID」、線は「線:元→先（i/n）」、線の名前は「流れの名前:ID」（検査で線との重なりを見る）。"""
    from pptx.util import Pt
    E = 12700
    lay = res["lay"]

    def X(v):
        return int(x0 + v * E)

    def Y(v):
        return int(y0 + v * E)

    import diagrams as DG
    groups = DG.icons().get("groups") or {}
    IS = lay["icon"]
    for fr in lay["frames"]:
        st = {"cloud": dict(line=RS.INK, dash=False, line_w=1.25), "region": dict(line=RS.AI, dash=True, line_w=1.0),
              "vpc": dict(line=RS.AI, dash=False, line_w=1.25), "zone": dict(line=RS.MUTED, dash=True, line_w=0.75),
              "subnet": dict(line=RS.RULE, dash=False, line_w=0.75)}[fr["kind"]]
        fill = None if fr["kind"] != "subnet" else (RS.PAPER if fr["area"] == "public" else RS.AI_TINT)
        RS.box(slide, X(fr["x"]), Y(fr["y"]), int(fr["w"] * E), int(fr["h"] * E), "", fill=fill, name=f"区画:{fr['kind']}", **st)
    for fr in lay["frames"]:   # 枠の札（枠の上の線にまたがる。白い地で線を隠す）
        if fr.get("lab"):
            lx, ly, lw, lh = fr["lab"]
            RS.box(slide, X(lx), Y(ly), int(lw * E), int(lh * E), "", fill=RS.PAPER, line=None, name="区画の札")
            gk = {"cloud": "aws_cloud", "region": "region", "vpc": "vpc"}.get(fr["kind"])
            lx += 2
            lw -= 2
            if m["aws"] and gk and groups.get(gk) and _png(groups[gk]):
                s = IS * 0.7
                slide.shapes.add_picture(str(_png(groups[gk])), X(lx), Y(ly + (lh - s) / 2), int(s * E), int(s * E)).name = f"区画の印:{fr['kind']}"
                lx += s + 2
                lw -= s + 2
            RS.textbox(slide, X(lx), Y(ly), int(lw * E), int(lh * E), fr["label"], pt=lay["spt"], bold=fr["kind"] != "zone",
                       color=RS.INK if fr["kind"] != "zone" else RS.MUTED, anchor=RS.MSO_ANCHOR.MIDDLE, name="区画の名前")
    for hd in lay["heads"]:
        ls = hd["text"].split("\n")
        RS.textbox(slide, X(hd["x"]), Y(hd["y"] - 1.5), int(hd["w"] * E), int((hd["h"] + 6) * E),
                   [ls[0]] + ls[1:], pt=lay["spt"], bold=True, color=RS.INK, align=RS.PP_ALIGN.CENTER, name="区画の名前")
    pt, spt, ipt, ip, it = lay["pt"], lay["spt"], lay["ipt"], lay["ip"], lay["it"]
    size = {"name": pt, "sub": spt, "id": ipt}
    M_LR, M_TB = 2.88, 1.44   # RS.textbox の余白（0.04in・0.02in）

    def tbox(x, y, w, h, t, z, bold=False, muted=False, name=None):
        # 幅は 0.3pt ずつ広げる（折り目を決める幅と検査の幅が EMU の丸めで食い違い、ちょうど入る行が検査で 2 行に数えられるのを防ぐ）
        RS.textbox(slide, X(x - M_LR - 0.3), Y(y - M_TB), int((w + 2 * M_LR + 0.6) * E), int((h + 2 * M_TB) * E), t, pt=z, bold=bold,
                   color=RS.MUTED if muted else RS.INK, name=name)

    def meas(t, w, z):
        return RS.text_h(t, int(max(w * 0.9, 8) * E), z, pad=0) / E   # slide_build の measure と同じ見積もり

    for b in lay["boxes"]:
        n = b["node"]
        ext = n["area"] in ("user", "external")
        if b.get("stack"):   # すべてのゾーンに置く要素（ゾーンの帯をまとめたとき）: 後ろに重ねた箱
            RS.box(slide, X(b["x"] + STACK), Y(b["y"] + STACK), int(b["w"] * E), int(b["h"] * E), "", fill=RS.PAPER, line=RS.AI, line_w=0.75,
                   name=f"構成の重ね:{b['id']}")
        RS.box(slide, X(b["x"]), Y(b["y"]), int(b["w"] * E), int(b["h"] * E), "", fill=RS.AI_TINT if n["area"] == "external" else RS.PAPER,
               line=RS.INK if ext else RS.AI, line_w=1.0, name=f"構成:{b['id']}")
        if b["copy"]:
            tbox(b["x"] + ip, b["y"] + ip, b["w"] - 2 * ip, meas(b["lines"][0][1], b["w"] - 2 * ip, spt), b["lines"][0][1], spt, bold=True,
                 muted=True, name=f"構成の字:{b['id']}")
            continue
        isz = IS if n.get("icon") else 0
        nw, head, _, below = box_parts(b["lines"], b["w"], pt, spt, ipt, isz, ip, meas, lay["words"])
        name = b["lines"][0][1]
        nh = meas(name, nw, pt)
        if below:   # アイコンの右では語の途中で折れる名前: アイコンの下に箱の幅いっぱいで
            tbox(b["x"] + ip, b["y"] + it + isz + 2, nw, nh, name, pt, bold=True, name=f"構成の字:{b['id']}")
        else:
            tbox(b["x"] + ip + (isz + 4 if isz else 0), b["y"] + it + max(0, (head - nh) / 2), nw, nh, name, pt, bold=True,
                 name=f"構成の字:{b['id']}")
        top = b["y"] + it + head + 2
        for k, t in b["lines"][1:]:
            h = meas(t, b["w"] - 2 * ip, size[k])
            tbox(b["x"] + ip, top, b["w"] - 2 * ip, h, t, size[k], muted=True, name=f"構成の字:{b['id']}")
            top += h
        if b.get("tag"):
            tx, ty, tw, th = b["tag"]
            num = m.get("numbered")   # 番号の札は塗って白い字（線の F の番号と見分ける）
            RS.box(slide, X(tx), Y(ty), int(tw * E), int(th * E), [{"t": n.get("mark", n["id"]), "pt": ipt, "muted": not num}], pt=ipt,
                   fill=RS.AI if num else RS.PAPER, line=RS.AI if num else RS.RULE, line_w=0.5, bold=bool(num),
                   color=RS.PAPER if num else RS.INK, name=f"構成の札:{b['id']}", inset=(0, 0, 0, 0))
        ic = n.get("icon")
        png = _png(ic["file"]) if isz and ic and ic.get("file") else None
        if png:
            slide.shapes.add_picture(str(png), X(b["x"] + ip), Y(b["y"] + it), int(IS * E), int(IS * E)).name = f"技術:{b['id']}"
        elif isz and ic:   # 利用者: 人の形（render_slides の icon_items。描く関数 draw_layout で置く）
            RS.draw_layout(slide, RS.icon_items("user", X(b["x"] + ip), Y(b["y"] + it), int(IS * E), f"人:{b['id']}"))
    for r in res["routes"]:
        f, ps = r["flow"], r["pts"]
        if not ps:
            continue
        segs = list(zip(ps, ps[1:]))
        for i, (p, q) in enumerate(segs):
            last = i == len(segs) - 1
            RS._seg(slide, (X(p[0]), Y(p[1])), (X(q[0]), Y(q[1])), arrow=last, color=RS.INK,
                    name=f"線:{f['from']}→{f['to']}" + (f"（{i + 1}/{len(segs)}）" if len(segs) > 1 else ""))
    for lb in res["labels"]:   # 白い地の上に置く（区画の線にかかる名前でも読める）。字の枠そのものを塗る
        tb = RS.textbox(slide, X(lb["x"]), Y(lb["y"]), int(lb["w"] * E), int(lb["h"] * E), lb["text"], pt=lay["ipt"], color=RS.INK,
                        align=RS.PP_ALIGN.CENTER, anchor=RS.MSO_ANCHOR.MIDDLE,
                        name=f"流れの名前:{lb['flow']}" + (f"@{lb['on']}" if lb.get("on") else ""))
        sh = tb if tb is not None else slide.shapes[-1]
        sh.fill.solid()
        sh.fill.fore_color.rgb = RS.PAPER
    _ = Pt


def r_cloud(deck, root, sec, RS=None):
    """クラウドの構成図の枚（冒頭の文は対応表の lead）。図の下に凡例の 1 行と、図に入らなかったものの注記。"""
    import render_slides as _RS
    RS = RS or _RS
    pol = RS.load_yaml(root, sec["source"]) or {}
    des = RS.load_yaml(root, sec["design"]) if sec.get("design") else None
    m = model(pol, des, numbered=not des)
    n_el = len(m["nodes"]) if m else 0
    title = RS._fill_title(sec.get("title", "クラウドの構成図"), [[]] * n_el, n_el)
    if not m:
        RS.missing_source_slide(deck, sec, [sec["source"]])
        return
    from pptx.util import Inches
    x, w = RS.MARGIN, RS.W - 2 * RS.MARGIN
    y = RS.BODY_TOP + Inches(0.05)
    leg = legend_text(m)
    size_of = lambda t: RS.text_h(t, w, RS.SIZES["note"], breaks="")  # noqa: E731  （凡例は下の帯の注記と同じく、句読点で改行しない）
    lh = size_of(leg)
    res = slide_build(m, RS, w, RS.BODY_BOTTOM - lh - Inches(0.1) - y)
    extra = slide_notes_of(res, m)
    if extra:   # 注記が増えた分だけ、図の高さを詰めて作り直す
        note_t = leg + " " + "。".join(extra)
        lh = size_of(note_t)
        res = slide_build(m, RS, w, RS.BODY_BOTTOM - lh - Inches(0.1) - y)
        extra = slide_notes_of(res, m)
    note_t = " ".join(x_ for x_ in (legend_text(m, res["lay"]["zmerge"]), "。".join(extra)) if x_)
    lh = size_of(note_t)   # 作り直しで注記が変わることがあるので、最後の文で測り直す
    later = bool(note_t) and y + int(res["lay"]["h"] * 12700) > RS.BODY_BOTTOM - lh   # 図の下に入らない凡例は次の枚へ送る
    if later:
        res = slide_build(m, RS, w, RS.TABLE_ROOM - y)
        note_t = " ".join(x_ for x_ in (legend_text(m, res["lay"]["zmerge"]), "。".join(slide_notes_of(res, m))) if x_)
    s = deck.add("図・表", title + ("（1/2）" if later else ""), covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"),
                 source=sec.get("source_label"))
    lay = res["lay"]
    x0 = x + max(0, (w - int(lay["w"] * 12700)) // 2)
    draw_slide(s, res, m, x0, y, RS)
    if later:
        s2 = deck.add("本文", re.split(r"[:：（(]", title)[0] + "の読み方（続き 2/2）", detail=sec.get("detail"), source=sec.get("source_label"))
        RS.body_text(s2, [t.strip() for t in re.split("。", note_t) if t.strip()])
    elif note_t:
        RS.textbox(s, x, min(y + int(lay["h"] * 12700) + Inches(0.08), RS.BODY_BOTTOM - lh), w, lh, note_t, pt=RS.SIZES["note"],
                   color=RS.MUTED, name="凡例", breaks="")
