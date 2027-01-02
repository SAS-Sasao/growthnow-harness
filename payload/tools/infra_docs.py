"""infra_docs — インフラ方針書（DOC-I01。要件定義チーム）とインフラ設計書（DOC-I02）・環境一覧（DOC-I11）・
パラメータシート（DOC-I12）（設計チーム）の組み立て。オーナー指示 2026-12-20。

- 原本: 要件定義の docs/01-requirements/04-plan/infra-policy.yaml（インフラ方針）と、設計の docs/02-design/07-infra/infra-design.yaml
  （インフラ設計）。形は req-docs・design-docs の schemas.md の「インフラ方針」「インフラ設計」
- 設計の原本は、インフラのリポジトリの infra-architect が読んで infra.yaml と IaC に起こす（二重に設計しない）。
  環境の ID（ENV-NN）は方針で振り、設計と infra.yaml は同じ ID を使う
- 図: 環境の全体像（environments）。環境ごとの置き場所と、どの環境からどの環境へ上げるか（反映の流れ）・写すか（複製）。
  HTML は tools/diagrams.py の KINDS、スライドは tools/render_slides.py の type: environments に、ここから足す（register・register_slides）
- Excel: 環境一覧（DOC-I11）とパラメータシート（DOC-I12。ネットワーク・通信の許可・構成・権限・秘密情報・暗号・監視・バックアップ）
- 検査: spec_check の I1（インフラ方針書）・I2（インフラ設計書）・I3（方針と設計のつながり）。どれもふだんは警告、
  警告の重さ（フェーズゲートで止めるか）は templates/standards/check-levels.yaml

中身は原本から作り、新しい事実は足さない。
"""
from __future__ import annotations

import pathlib

import source_yaml as yaml

import cloud_figure as CF

POLICY = "infra-policy.yaml"
DESIGN = "infra-design.yaml"
POLICY_PATH = "docs/01-requirements/04-plan/infra-policy.yaml"
DESIGN_PATH = "docs/02-design/07-infra/infra-design.yaml"
CHECKLIST = "templates/checklists/infra-policy.yaml"
POLICY_DOC, DESIGN_DOC = "DOC-I01", "DOC-I02"

# 人が読む面の項目名（render.LABELS に足す。YAML の項目名を見出しに出さない）
LABELS = {
    "principles": "方針の全体", "selection": "クラウドとサービスの選定",
    "cloud": "クラウドの構成", "components": "構成の要素（サービスとサーバ）", "flows": "通信の流れ", "provider": "提供元",
    "area": "置き場所の区画", "does": "していること", "zones": "置くゾーン", "component": "構成の要素", "flow": "通信の流れ", "availability": "可用性と冗長",
    "backup": "バックアップと復旧", "security": "セキュリティ", "operations": "運用と監視", "cost": "コストの方針",
    "iac": "IaC と変更管理", "nonfunctional": "非機能要件とのつながり", "open_questions": "未決",
    "policy": "方針", "place": "置き場所", "promote_from": "前の環境（ここから上げる）", "copies_from": "写す元の環境",
    "deploy_mode": "実装のデプロイのモード", "data": "入れるデータ", "built_when": "作る時期", "approval": "反映の承認",
    "meets": "インフラでの受け止め方", "in_policy": "方針の項目", "account": "アカウント", "region": "リージョン",
    "url": "URL", "iac_dir": "IaC の置き場所", "network": "ネットワーク", "traffic": "通信の許可", "cidr": "アドレスの範囲",
    "zone": "ゾーン", "routing": "経路", "action": "やること", "units": "台数", "monthly": "月額", "port": "ポート", "protocol": "プロトコル", "services": "構成", "service": "サービス",
    "size": "大きさ", "settings": "設定", "iam": "権限（IAM）", "allows": "許すこと", "secrets": "秘密情報の置き場所",
    "rotation": "入れ替え", "encryption": "暗号", "monitoring": "監視", "threshold": "閾値", "notify": "知らせる先",
    "keep": "残す期間", "rpo": "戻せる時点（RPO）", "rto": "再開までの時間（RTO）", "restore": "戻し方",
    "deploy_flow": "デプロイの流れ", "health": "疎通を確かめるパス",
}

POLICY_PARTS = [  # (項目, 章の名前)。目録の DOC-I01 の章と同じ並び
    ("principles", "方針の全体"), ("environments", "環境の方針"), ("selection", "クラウドとサービスの選定"),
    ("availability", "可用性と冗長"), ("backup", "バックアップと DR"), ("security", "セキュリティ"),
    ("operations", "運用と監視"), ("cost", "コストの方針"), ("iac", "IaC と変更管理"),
    ("nonfunctional", "非機能要件とのつながり"), ("open_questions", "未決"),
]
POLICY_ROW = ("name", "policy")             # 方針の行に要る欄（項目の名前・方針）
SEC_AREAS = ("認証", "権限", "暗号", "ネットワーク", "ログ")   # セキュリティの方針に要る観点（オーナー指示 2026-12-20）
DESIGN_PARTS = [
    ("environments", "環境一覧"), ("network", "ネットワーク"), ("traffic", "通信の許可"), ("services", "構成"),
    ("iam", "権限（IAM）"), ("secrets", "秘密情報の置き場所"), ("encryption", "暗号"), ("monitoring", "監視"),
    ("backup", "バックアップと復旧"), ("deploy_flow", "デプロイの流れ"), ("costs", "コストの見積"),
]
DESIGN_REQUIRED = {  # 設計の節ごとに全行に要る欄
    "environments": ("id", "name", "region", "url"), "network": ("env", "name", "cidr"),
    "traffic": ("env", "from", "to", "port"), "services": ("env", "name", "service", "size", "units"),
    "iam": ("env", "name", "allows"), "secrets": ("name", "place"), "encryption": ("of", "method"),
    "monitoring": ("env", "item", "threshold", "notify"), "backup": ("env", "of", "frequency", "keep"),
    "deploy_flow": ("step", "action"), "costs": ("env", "item"),
}
MODES = ("local", "poc", "aws")   # 実装チームのデプロイのモード（tools/deploy_gate.py と同じ）


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _rows(v) -> list[dict]:
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


def _empty(v) -> bool:
    return v in (None, "", [], {}) or (isinstance(v, str) and not v.strip())


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([] if _empty(v) else [v])


# ---------------------------------------------------------------- 環境の全体像（図の組み立て。HTML と PowerPoint で同じ）
def env_model(policy: dict | None, design: dict | None = None) -> list[dict]:
    """環境の並び: [{id, name, place, role, mode, sub, promote, copies, tbd, row, col}]。
    主の流れ（promote_from でつながる環境）を 1 段目に左から、写しの環境（copies_from）と単独の環境（PoC など）を 2 段目に置く。"""
    pol = _rows((policy or {}).get("environments"))
    des = {_s(r.get("id")): r for r in _rows((design or {}).get("environments"))}
    if not pol and des:   # 方針が無く設計だけある: 設計の行で描く
        pol = list(des.values())
    envs = []
    for r in pol:
        rid = _s(r.get("id"))
        d = des.get(rid, {})
        sub = []
        if d:
            sub = [x for x in (_s(d.get("region")), _s(d.get("account"))) if x]
        # 前の環境・写す元に自分を指す行は、線を引かない
        prev, src = ("" if _s(r.get(k)) == rid else _s(r.get(k)) for k in ("promote_from", "copies_from"))
        envs.append({"id": rid, "name": _s(r.get("name")) or rid, "place": _s(d.get("place") or r.get("place")),
                     "role": _s(r.get("role") or d.get("purpose")), "mode": _s(r.get("deploy_mode") or d.get("deploy_mode")),
                     "sub": "・".join(sub), "promote": prev, "copies": src,
                     "tbd": any("TBD" in _s(r.get(k)) for k in ("place", "name")) or _s(r.get("status")) == "未決"})
    ids = {e["id"] for e in envs}
    nxt = {e["promote"]: e["id"] for e in envs if e["promote"] in ids}
    heads = [e for e in envs if (not e["promote"] or e["promote"] not in ids) and e["id"] in nxt]
    chain: list[str] = []
    for h in heads:
        cur = h["id"]
        while cur and cur not in chain:
            chain.append(cur)
            cur = nxt.get(cur)
    for e in envs:
        e["last"] = bool(chain) and e["id"] == chain[-1]   # 反映の流れの最後（本番）。図で太い枠にする
        if e["id"] in chain:
            e["row"], e["col"] = 0, chain.index(e["id"])
    col_of = {e["id"]: e["col"] for e in envs if "col" in e}
    used: set[int] = set()
    for e in [e for e in envs if "col" not in e]:   # 写しの環境は元の真下、ほかは 2 段目の空いた列（主の流れが無ければ 1 段目に並べる）
        want = col_of.get(e["copies"]) if chain else None
        if want is None or want in used:
            want = next(c for c in range(len(envs) + 1) if c not in used)
        e["row"], e["col"] = (1 if chain else 0), want
        used.add(want)
    return envs


def mode_label(m: str) -> str:
    return {"local": "ローカルで実施まで", "poc": "簡易デプロイ（PoC）", "aws": "AWS へのデプロイ"}.get(m, "")


def mode_text(m: str) -> str:
    """表の升に出す言葉（決まった値でなければそのまま）。"""
    return mode_label(_s(m)) or _s(m)


VALUE_TEXT = {"deploy_mode": mode_text, "port": lambda v: str(v),
              "area": lambda v: CF.area_text(v), "zones": lambda v: CF.zones_text(v) if not isinstance(v, list) else "・".join(map(str, v))}   # render.py・render_slides.py の表の升で、決まった値を言葉にする（ポートは桁の区切りを入れない）


def env_lines(e: dict) -> tuple[str, str]:
    """箱の 1 行目（名前）と 2 行目（灰色）。設計があればリージョン・アカウント（方針の置き場所を具体にしたもの）、無ければ方針の置き場所。"""
    return e["name"], e["sub"] or e["place"]


def fig_environments(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """環境の全体像（HTML の SVG）。of: design のときは設計の環境（リージョン・アカウント）を 2 行目に足す。"""
    import diagrams as DG
    pol = data.get("infra-policy") if isinstance(data.get("infra-policy"), dict) else {}
    des = data.get("infra-design") if isinstance(data.get("infra-design"), dict) and of == "design" else None
    envs = env_model(pol, des)
    if not envs:
        return DG.missing("環境の全体像", "インフラ方針に環境（environments）が無い")
    f = DG.Fig("envs", doc_id)
    W = 980
    ncol = max(e["col"] for e in envs) + 1
    gap = 70
    bw = max(150, min(240, (W - gap * (ncol - 1)) / ncol))
    gap = (W - bw * ncol) / max(1, ncol - 1) if ncol > 1 else 0
    f.text(0, 4, "環境の全体像（置き場所と反映の流れ）", size=14, weight=700)
    rows = max(e["row"] for e in envs) + 1
    tw = (bw - 14) * 0.92

    def lines(e):   # (文字, 大きさ, 太さ, 色)。行ごとに改行する（名前が主、置き場所・役割は灰色、モードは墨）
        name, sub = env_lines(e)
        out = [(name, 12, 700, DG.T)] + [(t, 10, 400, DG.M) for t in (sub, e["role"]) if t]
        if e["mode"]:
            out.append((f"実装のデプロイ: {mode_label(e['mode'])}", 10, 600, DG.T))
        return out

    need = {e["id"]: max(70, sum(DG.text_h(t, tw, z) + 2 for t, z, _, _ in lines(e)) + 16) for e in envs}
    rh = [max([need[e["id"]] for e in envs if e["row"] == r] or [70]) for r in range(rows)]
    ys = [40]
    for r in range(1, rows):
        ys.append(ys[-1] + rh[r - 1] + 56)
    pos = {}
    for e in envs:
        x = e["col"] * (bw + gap)
        y = ys[e["row"]]
        h = rh[e["row"]]
        prod = e["last"]
        single = not e["promote"] and not e["copies"] and e["row"] == 1
        f.add(DG.rect(x, y, bw, h, fill=DG.SYSF if prod else DG.BG2, stroke=DG.WARN if e["tbd"] else (DG.AC if prod else DG.BD),
                      dash=single or e["tbd"], sw=2.0 if prod else 1.3))
        ls = lines(e)
        top = y + (h - sum(DG.text_h(t, tw, z) + 2 for t, z, _, _ in ls)) / 2
        for t, z, wt, col in ls:
            top += f.text(x + bw / 2, top, t, size=z, weight=wt, fill=col, width=tw, anchor="middle") + 2
        pos[e["id"]] = (x, y, bw, h)
    for e in envs:
        if e["promote"] in pos:
            ax, ay, aw, ah = pos[e["promote"]]
            bx, by, bw_, bh = pos[e["id"]]
            yy = ay + min(ah, bh) / 2
            f.arrow([(ax + aw + 2, yy), (bx - 2, yy)], color=DG.AC, marker="aA", sw=1.8)
            f.text((ax + aw + bx) / 2, yy - 18, "反映", size=10, fill=DG.M, anchor="middle")
        if e["copies"] in pos:
            ax, ay, aw, ah = pos[e["copies"]]
            bx, by, bw_, bh = pos[e["id"]]
            cx = bx + bw_ / 2 if abs((ax + aw / 2) - (bx + bw_ / 2)) < 1 else ax + aw / 2
            f.arrow([(cx, ay + ah + 2), (cx, by - 2)], color=DG.M, marker="a", dash=True)
            f.text(cx + 8, (ay + ah + by) / 2 - 7, "複製", size=10, fill=DG.M)
    H = ys[-1] + rh[-1] + 14
    H += f.legend(0, H, [("sys", "反映の流れの最後の環境（本番）"), ("box", "ほかの環境"), ("line", "反映の流れ（前の環境で確かめてから上げる）"),
                         ("dline", "複製（待機の環境）・単独の環境（破線の枠）")], width=W)
    n_flow = sum(1 for e in envs if e["promote"] in pos)
    return f.wrap(W, H, f"環境の全体像。環境 {len(envs)} 個の置き場所と、反映の流れ {n_flow} 本を示す。", purpose=purpose, detail=detail,
                  fig_id="fig-environments")


def register(DG) -> None:
    """tools/diagrams.py の KINDS に環境の全体像を足す（diagrams の末尾から呼ぶ）。"""
    DG.KINDS.setdefault("environments", ("環境の全体像", fig_environments, ()))
    DG.KINDS.setdefault("cloud_overview", ("クラウドの構成図", CF.fig_cloud, ()))
    DG.FILE_WORDS.setdefault("infra-policy", "インフラ方針")


# ---------------------------------------------------------------- スライド（tools/render_slides.py の type: environments）
def box_lines(e: dict, with_role: bool = True) -> list[str]:
    name, sub = env_lines(e)
    return [t for t in (name, sub, e["role"] if with_role else "", f"実装のデプロイ: {mode_label(e['mode'])}" if e["mode"] else "") if t]


def slide_layout(envs: list[dict], x: int, y: int, w: int, RS, with_role: bool = True) -> tuple[list[dict], int]:
    """箱の位置（EMU）と、図の高さ。with_role: 箱に役割の文を入れる（入らなければ外す。役割は次の表にある）。"""
    from pptx.util import Inches
    ncol = max(e["col"] for e in envs) + 1
    gap = Inches(0.75)
    bw = int(min(Inches(2.6), (w - gap * (ncol - 1)) / ncol))
    gap = int((w - bw * ncol) / max(1, ncol - 1)) if ncol > 1 else 0
    pt = RS.SIZES["box"]
    rows = max(e["row"] for e in envs) + 1
    hs = {}
    for e in envs:
        text = "\n".join(box_lines(e, with_role))
        hs[e["id"]] = max(Inches(0.9), RS.text_h(text, bw - Inches(0.1), pt) + Inches(0.12))
    rh = [max([hs[e["id"]] for e in envs if e["row"] == r] or [Inches(0.9)]) for r in range(rows)]
    ys = [y]
    for r in range(1, rows):
        ys.append(ys[-1] + rh[r - 1] + Inches(0.55))
    out = [{**e, "x": x + e["col"] * (bw + gap), "y": ys[e["row"]], "w": bw, "h": rh[e["row"]], "with_role": with_role} for e in envs]
    return out, ys[-1] + rh[-1] - y


def draw_environments(slide, items: list[dict], RS) -> None:
    from pptx.util import Inches
    shapes = {}
    pt = RS.SIZES["box"]
    for e in items:
        name, sub = env_lines(e)
        lines = [{"t": name, "bold": True}]
        lines += [{"t": t, "muted": True, "pt": max(RS.MIN_PT, pt - 1)} for t in (sub, e["role"] if e.get("with_role", True) else "") if t]
        if e["mode"]:
            lines.append({"t": f"実装のデプロイ: {mode_label(e['mode'])}", "pt": max(RS.MIN_PT, pt - 1)})
        prod = e["last"]
        single = not e["promote"] and not e["copies"] and e["row"] == 1
        shapes[e["id"]] = RS.box(slide, e["x"], e["y"], e["w"], e["h"], lines, pt=pt, fill=RS.AI_TINT if prod else RS.PAPER,
                                 line=RS.AI, dash=single or e["tbd"], line_w=1.5 if prod else 1.0, name=f"環境:{e['name']}")
    for e in items:
        if e["promote"] in shapes:
            a, b = shapes[e["promote"]], shapes[e["id"]]
            p, q = RS._site(a, "right"), RS._site(b, "left")
            yy = min(p[1], q[1])
            RS._seg(slide, (p[0], yy), (q[0], yy), begin=(a, "right"), end=(b, "left"), arrow=True, name=f"線:{e['promote']}→{e['id']}")
            if q[0] > p[0]:   # 前の環境が右や真下にあるとき（枝分かれ）は、幅が負の図形になるので札を置かない
                RS.textbox(slide, p[0], yy - Inches(0.3), q[0] - p[0], Inches(0.26), "反映", pt=RS.SIZES["note"], color=RS.MUTED,
                           align=RS.PP_ALIGN.CENTER, name="線の札")
        if e["copies"] in shapes:
            a, b = shapes[e["copies"]], shapes[e["id"]]
            p, q = RS._site(a, "bottom"), RS._site(b, "top")
            RS._seg(slide, p, (p[0], q[1]) if abs(p[0] - q[0]) > 2 else q, begin=(a, "bottom"), end=(b, "top") if abs(p[0] - q[0]) <= 2 else None,
                    arrow=True, dash=True, name=f"線:{e['copies']}→{e['id']}")
            RS.textbox(slide, p[0] + Inches(0.08), p[1] + Inches(0.12), Inches(0.8), Inches(0.26), "複製", pt=RS.SIZES["note"], color=RS.MUTED,
                       name="線の札")


def r_environments(deck, root, sec, RS=None):
    """環境の全体像の枚（冒頭の文は対応表の lead）。図の下に凡例の 1 行。入らなければ表は次の枚（type: table で別に書く）。"""
    import render_slides as _RS
    RS = RS or _RS
    pol = RS.load_yaml(root, sec["source"]) or {}
    des = RS.load_yaml(root, sec["design"]) if sec.get("design") else None
    envs = env_model(pol, des)
    title = RS._fill_title(sec.get("title", "環境の全体像"), [[]] * len(envs), len(envs))
    if not envs:
        RS.missing_source_slide(deck, sec, [sec["source"]])
        return
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    from pptx.util import Inches
    x, y, w = RS.MARGIN, RS.BODY_TOP + Inches(0.05), RS.W - 2 * RS.MARGIN
    leg = ("太い枠と薄い藍の地は反映の流れの最後の環境（本番）。実線の矢印は反映の流れ（前の環境で確かめてから上げる）、"
           "破線の矢印は複製（待機の環境）、破線の枠は流れの外の単独の環境（PoC など）")
    lh = RS.text_h(leg, w, RS.SIZES["note"])
    room = RS.BODY_BOTTOM - lh - Inches(0.15) - y
    items, h = slide_layout(envs, x, y, w, RS)
    if h > room:   # 入らなければ箱から役割の文を外す（役割は次の枚の表にある）
        items, h = slide_layout(envs, x, y, w, RS, with_role=False)
    draw_environments(s, items, RS)
    RS.textbox(s, x, min(y + h + Inches(0.15), RS.BODY_BOTTOM - lh), w, lh, leg, pt=RS.SIZES["note"], color=RS.MUTED, name="凡例")


def register_slides(RS) -> None:
    RS.RENDERERS.setdefault("environments", lambda deck, root, sec: r_environments(deck, root, sec, RS))
    RS.TYPE_LABEL.setdefault("environments", "環境の全体像")
    RS.RENDERERS.setdefault("cloud_overview", lambda deck, root, sec: CF.r_cloud(deck, root, sec, RS))
    RS.TYPE_LABEL.setdefault("cloud_overview", "クラウドの構成図")
    RS.VALUE_TEXT.update(VALUE_TEXT)


# ---------------------------------------------------------------- Excel（環境一覧 DOC-I11・パラメータシート DOC-I12）
ENV_COLS = [("環境", 16, "text"), ("用途", 30, "text"), ("置き場所", 18, "text"), ("アカウント", 22, "text"), ("リージョン", 16, "text"),
            ("URL", 34, "text"), ("実装のデプロイのモード", 14, "text"), ("前の環境", 14, "text"), ("IaC の置き場所", 16, "text"),
            ("状態", 8, "text"), ("ID", 9, "id")]
PARAM_SHEETS = [  # (シート, 節, [(見出し, 幅, 種類, 欄)])
    ("ネットワーク", "network", [("環境", 14, "text", "env"), ("名前", 24, "text", "name"), ("種類", 12, "text", "kind"),
                              ("アドレスの範囲", 18, "text", "cidr"), ("ゾーン", 16, "text", "zone"), ("経路", 40, "text", "routing"),
                              ("ID", 8, "id", "id")]),
    ("通信の許可", "traffic", [("環境", 14, "text", "env"), ("元", 24, "text", "from"), ("行き先", 24, "text", "to"),
                             ("ポート", 10, "text", "port"), ("プロトコル", 10, "text", "protocol"), ("目的", 36, "text", "purpose"),
                             ("非機能要件", 14, "text", "nf"), ("ID", 8, "id", "id")]),
    ("構成", "services", [("環境", 14, "text", "env"), ("役割", 22, "text", "name"), ("サービス", 22, "text", "service"),
                        ("大きさ", 20, "text", "size"), ("台数", 8, "text", "units"), ("設定", 44, "text", "settings"),
                        ("非機能要件", 14, "text", "nf"), ("ID", 8, "id", "id")]),
    ("権限", "iam", [("環境", 14, "text", "env"), ("ロール", 26, "text", "name"), ("誰が使う", 24, "text", "who"),
                   ("許すこと", 50, "text", "allows"), ("ID", 8, "id", "id")]),
    ("秘密情報", "secrets", [("秘密情報", 26, "text", "name"), ("置き場所", 24, "text", "place"), ("読む人・仕組み", 28, "text", "who"),
                          ("入れ替え", 26, "text", "rotation"), ("ID", 8, "id", "id")]),
    ("暗号", "encryption", [("対象", 28, "text", "of"), ("方法", 40, "text", "method"), ("鍵", 30, "text", "key"), ("ID", 8, "id", "id")]),
    ("監視", "monitoring", [("環境", 14, "text", "env"), ("項目", 28, "text", "item"), ("閾値", 26, "text", "threshold"),
                          ("知らせる先", 28, "text", "notify"), ("いつ", 20, "text", "when"), ("非機能要件", 14, "text", "nf"),
                          ("ID", 8, "id", "id")]),
    ("バックアップ", "backup", [("環境", 14, "text", "env"), ("対象", 22, "text", "of"), ("方法", 30, "text", "method"),
                             ("頻度", 14, "text", "frequency"), ("残す期間", 20, "text", "keep"), ("戻せる時点（RPO）", 16, "text", "rpo"),
                             ("再開までの時間（RTO）", 16, "text", "rto"), ("戻し方", 34, "text", "restore"), ("非機能要件", 14, "text", "nf"),
                             ("ID", 8, "id", "id")]),
]


def _cell(v, names: dict) -> str:
    if _empty(v):
        return ""
    if isinstance(v, list):
        return "\n".join(_cell(x, names) for x in v if not _empty(x))
    if isinstance(v, dict):
        return "\n".join(f"{k}: {_cell(x, names)}" for k, x in v.items() if not _empty(x))
    s = str(v)
    return names.get(s, s)


def _env_names(policy: dict, design: dict) -> dict:
    return {_s(r.get("id")): _s(r.get("name")) for r in _rows((policy or {}).get("environments")) + _rows((design or {}).get("environments"))
            if _s(r.get("id")) and _s(r.get("name"))}


def build_xlsx(kind: str, data: dict, path: pathlib.Path, today: str = "", lay: dict | None = None) -> list[str]:
    """kind: env（環境一覧）・params（パラメータシート）。設計の原本が無ければ作らず理由を返す。"""
    import render_forms
    import req_sheet
    from openpyxl import Workbook
    import doc_style as ST
    design = data.get("infra-design") if isinstance(data.get("infra-design"), dict) else {}
    policy = data.get("infra-policy") if isinstance(data.get("infra-policy"), dict) else {}
    if not design:
        return [f"インフラ設計の原本が無い（{DESIGN_PATH}。作らなかった）"]
    names = _env_names(policy, design)
    pol_env = {_s(r.get("id")): r for r in _rows(policy.get("environments"))}
    wb = Workbook()
    ST.excel_workbook(wb)
    warns: list[str] = []
    if kind == "env":
        rows = []
        for r in _rows(design.get("environments")):
            p = pol_env.get(_s(r.get("id")), {})
            rows.append([_s(r.get("name")) or names.get(_s(r.get("id")), ""), _cell(r.get("purpose") or p.get("role"), names),
                         _cell(r.get("place") or p.get("place"), names), _cell(r.get("account"), names), _cell(r.get("region"), names),
                         _cell(r.get("url"), names), mode_text(r.get("deploy_mode") or p.get("deploy_mode")),
                         names.get(_s(p.get("promote_from")), _s(p.get("promote_from"))), _cell(r.get("iac_dir"), names),
                         _cell(r.get("status") or p.get("status"), names), _s(r.get("id"))])
        ws = wb.active
        ws.title = "環境一覧"
        warns += req_sheet._sheet(ws, ENV_COLS, rows, wb=wb,
                                  note=f"環境 {len(rows)} 個。アカウント・リージョン・URL はインフラ設計の環境一覧、用途と反映の流れ（前の環境）はインフラ方針の"
                                       "環境の方針から。実際に反映した日と IaC の版は、アプリのリポジトリの環境の記録（インフラの担当が書く）にある。")
        src = "本表はインフラ設計書の環境一覧と、インフラ方針書の環境の方針から作った。"
    else:
        first = True
        for title, key, cols in PARAM_SHEETS:
            rows = [[_cell(r.get(c[3]), names) if c[2] != "id" else _s(r.get("id")) for c in cols] for r in _rows(design.get(key))]
            ws = wb.active if first else wb.create_sheet(title)
            ws.title = title
            first = False
            warns += req_sheet._sheet(ws, [c[:3] for c in cols], rows, wb=wb,
                                      note=f"{title} {len(rows)} 行。インフラ設計書の「{LABELS.get(key, key)}」の節から作った。"
                                           "インフラのリポジトリの環境の設計（infra-architect が書く）と IaC は、この値を写して作る。")
        src = "本表はインフラ設計書（ネットワーク・通信の許可・構成・権限・秘密情報・暗号・監視・バックアップ）から作った。"
    render_forms.source_sheet(wb, src, {"date": today})
    render_forms.finish_book(wb, lay or {})
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return warns


# ---------------------------------------------------------------- 検査（spec_check の I1・I2・I3）
def load_checklist(root: pathlib.Path) -> dict:
    for base in (root, pathlib.Path(__file__).resolve().parent.parent):
        p = base / CHECKLIST
        if p.exists():
            return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {}


def _at(doc: dict, path: str):
    v = doc
    for k in path.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def item_filled(doc: dict, it: dict) -> bool:
    """点検表の項目が原本に書かれているか。key に中身があり、where（{欄: 値}）があれば当たる行がある。"""
    v = _at(doc, it["key"]) if it.get("key") else None
    if _empty(v):
        return False
    where = it.get("where") or {}
    if where:
        rows = _rows(v)
        return any(all(str(val) in _s(r.get(k)) for k, val in where.items()) for r in rows)
    return True


def _mode_once(envs: list[dict], what: str) -> list[str]:
    """実装チームのデプロイのモード poc・aws が出す先は 1 つずつ（tools/deploy_gate.py の環境の記録は poc と aws の 2 行。
    上の環境への反映はリリースの手続きで、モードでは出さない）。"""
    out = []
    for m in ("poc", "aws"):
        hit = [_s(e.get("name")) or _s(e.get("id")) for e in envs if _s(e.get("deploy_mode")) == m]
        if len(hit) > 1:
            out.append(f"{what}で実装のデプロイのモード {m} の出す先が {len(hit)} つある（{'・'.join(hit)}）。1 つにする"
                       "（ほかの環境へはリリースの手続きで反映する）")
    return out


def check_policy(doc, nfr: dict | None, release: str | None = None, checklist: dict | None = None,
                 has_plan: bool = False) -> list[tuple[str, str, str]]:
    """I1 インフラ方針書: [(level, code, msg)]。原本が無い・必須（点検表の key）が空・環境の欄の欠けは、
    欠けは警告。行の形の誤り（項目・方針の無い行・知らないモード）はいつもエラー。
    has_plan: PJ 計画（plan.yaml）がある案件だけ「原本が無い」を言う（要件定義を始めたばかりの案件で騒がない）。"""
    out: list[tuple[str, str, str]] = []
    soft = "warn"   # 重さは優先度の表（check_levels）
    if not isinstance(doc, dict) or not doc:
        if has_plan or release == "req":
            out.append((soft, "I1.原本", f"インフラ方針（{POLICY}）が無い。要件定義チームの infra-planner が、環境・クラウドの選定・可用性・"
                                    "バックアップと DR・セキュリティ・運用と監視・コスト・IaC と変更管理の方針を、非機能要件を根拠に書く"))
        return out
    for key, name in POLICY_PARTS:
        if key in ("principles", "environments", "nonfunctional", "open_questions"):
            continue
        for i, r in enumerate(_rows(doc.get(key)), 1):
            lack = [k for k in POLICY_ROW if _empty(r.get(k))]
            if lack:
                out.append(("error", "I1", f"インフラ方針の「{name}」の {i} 行目に {'・'.join({'name': '項目', 'policy': '方針'}[k] for k in lack)} が無い"))
            elif _empty(r.get("nf")) and _empty(r.get("reason")):
                out.append(("warn", "I1", f"インフラ方針の「{name}」の「{_s(r.get('name'))}」に根拠（非機能要件の nf か理由 reason）が無い"))
    envs = _rows(doc.get("environments"))
    ids = {_s(e.get("id")) for e in envs}
    for e in envs:
        name = _s(e.get("name")) or _s(e.get("id")) or "名前の無い環境"
        lack = [lab for k, lab in (("id", "ID"), ("name", "名前"), ("role", "役割"), ("place", "置き場所")) if _empty(e.get(k))]
        if lack:
            out.append((soft, "I1", f"インフラ方針の環境「{name}」に {'・'.join(lack)} が無い"))
        m = _s(e.get("deploy_mode"))
        if m and m not in MODES:
            out.append(("error", "I1", f"インフラ方針の環境「{name}」の実装のデプロイのモード「{m}」が無い（使えるもの: {'・'.join(MODES)}）"))
        for k in ("promote_from", "copies_from"):
            if _s(e.get(k)) and _s(e.get(k)) not in ids:
                out.append(("error", "I1", f"インフラ方針の環境「{name}」の {LABELS[k]}「{_s(e.get(k))}」が環境の一覧に無い"))
    out += [("error", "I1", m) for m in _mode_once(envs, "インフラ方針")]
    sec = " ".join(_s(r.get("name")) + _s(r.get("policy")) for r in _rows(doc.get("security")))
    miss = [a for a in SEC_AREAS if a not in sec] if _rows(doc.get("security")) else []
    if miss:
        out.append((soft, "I1", f"インフラ方針のセキュリティに {'・'.join(miss)} の方針が無い（無くてよい理由があれば、その項目の行に書く）"))
    for it in (checklist or {}).get("items") or []:
        if int(it.get("level", 1)) < 2 or not it.get("key"):
            continue
        if not item_filled(doc, it):
            out.append((soft, "I1", f"インフラ方針の記載事項「{it.get('chapter', '')} {it['name']}」が空。書く所: {it['key']}"
                                    + (f"（{'・'.join(f'{k}: {v}' for k, v in it['where'].items())} の行）" if it.get("where") else "")))
    # 非機能要件とのつながり: インフラが受け止める区分の非機能要件が、方針のどこにも出てこない
    cited = {_s(x) for key, _ in POLICY_PARTS for r in _rows(doc.get(key)) for x in _as_list(r.get("nf"))}
    for nf in _rows((nfr or {}).get("items")):
        if _s(nf.get("category")) in ("可用性", "セキュリティ", "運用・保守性") and _s(nf.get("id")) not in cited:
            out.append(("warn", "I1", f"非機能要件 {_s(nf.get('id'))}（{_s(nf.get('category'))}）を受け止める方針が無い"
                                      "（非機能要件とのつながりの表か、各方針の nf に書く。インフラで受けないなら理由を書く）"))
    return out


def check_cloud(policy, architecture=None, tech_stack=None, release: str | None = None) -> list[tuple[str, str, str]]:
    """I4 クラウドの構成図の原本 / I5 方式設計・技術スタックとの食い違い（中身は tools/cloud_figure.py の check）。"""
    return CF.check(policy if isinstance(policy, dict) else None, architecture if isinstance(architecture, dict) else None,
                    tech_stack if isinstance(tech_stack, dict) else None, release)


def check_cloud_refs(policy, design) -> list[tuple[str, str, str]]:
    """I3: インフラ設計の行が当てる構成図の区画・通信の流れ・要素が方針に無い（tools/cloud_figure.py の check_design_refs）。"""
    return CF.check_design_refs(policy if isinstance(policy, dict) else None, design if isinstance(design, dict) else None)


def check_design(doc, policy: dict | None, release: str | None = None, has_design: bool = False) -> list[tuple[str, str, str]]:
    """I2 インフラ設計書 / I3 方針と設計のつながり。欠けは警告。
    has_design: 設計を始めた案件（docs/02-design に原本がある）だけ「原本が無い」を言う。"""
    out: list[tuple[str, str, str]] = []
    soft = "warn"   # 重さは優先度の表（check_levels）
    if not isinstance(doc, dict) or not doc:
        if has_design or release == "spec":
            out.append((soft, "I2", f"インフラ設計（{DESIGN}）が無い。設計チームの infra-planner が、インフラ方針から環境一覧・ネットワーク・"
                                    "構成・セキュリティ・監視・バックアップ・デプロイの流れ・コストの見積を書く（インフラのリポジトリはこれを読んで IaC にする）"))
        return out
    for key, name in DESIGN_PARTS:
        rows = _rows(doc.get(key))
        if not rows:
            out.append((soft, "I2", f"インフラ設計の「{name}」（{key}）が空"))
            continue
        need = DESIGN_REQUIRED.get(key, ())
        for i, r in enumerate(rows, 1):
            lack = [LABELS.get(k, k) if k not in ("id", "name", "env") else {"id": "ID", "name": "名前", "env": "環境"}[k]
                    for k in need if _empty(r.get(k))]
            if lack:
                out.append((soft, "I2", f"インフラ設計の「{name}」の {i} 行目（{_s(r.get('name') or r.get('item') or r.get('id'))}）に "
                                        f"{'・'.join(lack)} が無い"))
    import estimate
    for i, r in enumerate(_rows(doc.get("costs")), 1):
        if estimate.read_monthly(r.get("monthly")) is None:
            out.append((soft, "I2.月額", f"インフラ設計の「コストの見積」の {_s(r.get('id')) or f'{i} 行目'} の monthly「{_s(r.get('monthly'))}」を金額として読み切れないので、"
                                        "費用の表は千円にせず原文のまま出る（「約 18 万円」「18〜20 万円」「180000」の形で書く。ドルは円にする）"))
    envs = {_s(r.get("id")) for r in _rows(doc.get("environments"))}
    for key, name in DESIGN_PARTS:
        if key == "environments":
            continue
        for r in _rows(doc.get(key)):
            for e in (_s(x) for x in _as_list(r.get("env"))):
                if e and e not in envs and e not in ("共通", "—", "-"):
                    out.append(("error", "I2", f"インフラ設計の「{name}」が環境の一覧に無い環境「{e}」を指している（環境の ID・「共通」・「—」）"))
    for r in _rows(doc.get("environments")):
        m = _s(r.get("deploy_mode"))
        if m and m not in MODES:
            out.append(("error", "I2", f"インフラ設計の環境「{_s(r.get('name'))}」の実装のデプロイのモード「{m}」が無い（{'・'.join(MODES)}）"))
    out += [("error", "I2", m) for m in _mode_once(_rows(doc.get("environments")), "インフラ設計")]
    # I3: 方針の環境と設計の環境がそろっているか（設計が方針に無い環境を作る・方針の環境を設計が落とす）
    pol = {_s(r.get("id")): r for r in _rows((policy or {}).get("environments"))}
    if pol:
        for i in sorted(envs - set(pol)):
            out.append((soft, "I3", f"インフラ設計の環境 {i} がインフラ方針に無い（方針に足すか、ID を方針にそろえる）"))
        for i in sorted(set(pol) - envs):
            out.append((soft, "I3", f"インフラ方針の環境 {i}（{_s(pol[i].get('name'))}）がインフラ設計の環境一覧に無い"))
        des = {_s(r.get("id")): r for r in _rows(doc.get("environments"))}
        for i in sorted(set(pol) & envs):
            a, b = _s(pol[i].get("deploy_mode")), _s(des[i].get("deploy_mode"))
            if a and b and a != b:
                out.append(("error", "I3", f"環境 {i} の実装のデプロイのモードが方針（{a}）と設計（{b}）で違う"))
    elif release == "spec":
        out.append(("error", "I3", "インフラ方針が無いまま設計した（要件の承認の前にインフラ方針を書く）"))
    return out
