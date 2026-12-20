"""design_figs — 基本設計の一覧の図（オーナー指摘 2026-12-20）。tools/diagrams.py の KINDS に足す（diagrams の末尾で登録）。

- design_screen_flow: 画面遷移図（画面一覧 DOC-D13）。設計の画面一覧の next で結ぶ。並べ方は要件の想定の遷移図と同じ（tools/req_model.py）
- er: ER 図（エンティティ一覧 DOC-D17）。エンティティの箱に主キーと外部キーの属性、外部キーの向きに矢印（多 → 1）
- data_flow: データフロー（外部 IF 一覧 DOC-D15）。左に受ける相手・右に送る相手、真ん中に本システム。矢印に IF の名前と頻度

原本は data["_design"]（tools/design_books.py の Model。render が入れる）。線は箱と箱の間の通り道だけを通し、箱を横切らない。
箱の文字は「…」で切らない（diagrams の Fig.box が箱を高くする）。
"""
from __future__ import annotations

BW, BH = 180.0, 46.0


def _model(data):
    return data.get("_design")


def fig_design_screen_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    import req_model as RM
    m = _model(data)
    scs = []
    for x in (m.items("screens") if m else []):
        sid = DG.norm(x.get("id"))
        if not sid:
            continue
        typ = DG.norm(x.get("type") or (m.fr_screens.get(sid) or {}).get("type"))
        scs.append({"id": sid, "name": DG.norm(x.get("name")), "type": typ, "to": [DG.norm(n) for n in DG._as_list(x.get("next"))],
                    "users": x.get("roles") or x.get("users")})
    if not scs:
        return DG.missing("画面遷移図", "設計の画面一覧が無い")
    edges = [e for e in RM.screen_edges(scs) if not e["inferred"]]   # 設計では遷移先を書いたものだけ（推さない）
    by = {s["id"]: s for s in scs}
    ids = list(by)
    layer = RM.screen_layers(scs, edges)
    blocks = RM.flow_pages(ids, {i: RM.stype(by[i]) for i in ids}, edges, layer, max_rows=10 ** 6)
    GX, GY = 64.0, 26.0
    f = DG.Fig("dsflow", doc_id)
    f.text(0, 4, f"画面遷移図（画面 {len(scs)}・遷移 {len(edges)}）", size=14, weight=700)
    y, W, n_back = 28.0, 640.0, 0
    for k, pg in enumerate(blocks):
        sel = set(pg)
        es = [e for e in edges if e["from"] in sel and e["to"] in sel]
        grid = RM.flow_grid(pg, es, RM.screen_layers([by[i] for i in pg], es))
        if len(blocks) > 1:
            menus = [by[i] for i in pg if RM.stype(by[i]) == "メニュー"]
            head = "・".join(DG.norm(x.get("name")) for x in menus) or "その他の画面"
            f.text(0, y + 12, f"{k + 1}. {head}から", size=12, weight=700)
            y += 18
        box, routes = RM.flow_routes(grid, es, bw=BW, bh=BH + 8, gx=GX, gy=GY, x0=0, y0=y)
        for r in routes:
            if r["back"] or not r["pts"]:
                n_back += r["back"]
                continue
            f.arrow(r["pts"], color=DG.AC, sw=1.2)
        for i, (x, yy) in box.items():
            ty = RM.stype(by[i])
            f.box(x, yy, BW, BH + 8, by[i]["name"] or i, sub="［" + (DG.SCREEN_TYPE_MARK.get(ty, ty) or "種類 未定") + "］", size=11,
                  fill=DG.SYSF if ty in RM.HUB_TYPES else DG.BG2, stroke=DG.AC, href=f"#id-{i}", ref=i,
                  sw=1.6 if ty in RM.HUB_TYPES else 1.3)
        ncol = max(c for c, _ in grid.values()) + 1
        nrow = max(r_ for _, r_ in grid.values()) + 1
        W = max(W, ncol * (BW + GX) - GX)
        y += GY + nrow * (BH + 8 + GY) + 10
    H = y + 4
    H += f.legend(0, H, [("box", "画面"), ("sys", "ログイン・メニュー"), ("line", "遷移（画面一覧の次の画面）")], width=W)
    notes = ["列は左から遷移の順（ログイン → メニュー → 検索と一覧 → 照会 → 登録・更新 など）。［ ］は画面の種類"]
    if n_back:
        notes.append(f"戻る遷移 {n_back} 本は図に描いていない（下の遷移の表にある）")
    no_next = [by[i]["name"] for i in ids if not by[i]["to"] and not any(e["to"] == i for e in edges)]
    if no_next:
        notes.append("どの画面ともつながっていない画面: " + "・".join(no_next) + "（画面一覧の次の画面を確かめる）")
    return f.wrap(W, H, f"画面遷移図。画面 {len(scs)}、遷移 {len(edges)}。左のログインとメニューから各画面へ進む順に並べる。",
                  purpose=purpose, detail=detail, notes=notes, fig_id="fig-design-screen-flow")


def _rel_pairs(m) -> list[tuple[str, str, str]]:
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    out = []
    for e in m.entities:
        for a in e.get("attributes") or []:
            if isinstance(a, dict) and DG.norm(a.get("fk")):
                en = DG.norm(a["fk"]).split(".")[0]
                tgt = m.entity(en)
                if tgt is not None:
                    out.append((DG.norm(e.get("id")), DG.norm(tgt.get("id")), DG.norm(a.get("name"))))
    return out


def fig_er(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """ER 図。指される側（親）を上の段、指す側（子）を下の段に置く（段は外部キーをたどった深さ）。
    矢印は子の箱の上の辺 → 段の間の通り道 → （段を飛ぶときは列の間の縦の通り道）→ 親の箱の下の辺。箱を横切らない。"""
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    m = _model(data)
    ents = list(m.entities) if m else []
    if not ents:
        return DG.missing("ER 図", "エンティティの定義が無い")
    rels = [(a, b, lab) for a, b, lab in _rel_pairs(m) if a != b]
    ids = [DG.norm(e.get("id")) for e in ents]
    by = {DG.norm(e.get("id")): e for e in ents}
    parents = {i: [b for a, b, _ in rels if a == i] for i in ids}
    depth: dict[str, int] = {}

    def dep(i, seen=()):
        if i in depth:
            return depth[i]
        if i in seen:
            return 0
        depth[i] = 1 + max((dep(p, seen + (i,)) for p in parents[i]), default=-1)
        return depth[i]
    for i in ids:
        dep(i)
    NCOL, GX, X0 = 4, 64.0, 44.0
    rows: list[list[str]] = []
    col_x: dict[str, float] = {}
    for d in range(max(depth.values()) + 1):
        layer = [i for i in ids if depth[i] == d]
        # 親の位置の平均で並べる（線の交わりを減らす）
        layer.sort(key=lambda i: (sum(col_x.get(p, 0) for p in parents[i]) / max(1, len(parents[i])), i))
        for k in range(0, len(layer), NCOL):
            rows.append(layer[k:k + NCOL])
            for j, i in enumerate(layer[k:k + NCOL]):
                col_x[i] = X0 + j * (BW + GX)
    row_of = {i: r for r, row in enumerate(rows) for i in row}

    def sub(e):
        pk = [DG.norm(a.get("name")) for a in e.get("attributes") or [] if isinstance(a, dict) and a.get("pk")]
        fk = [DG.norm(a.get("name")) for a in e.get("attributes") or [] if isinstance(a, dict) and not a.get("pk") and DG.norm(a.get("fk"))]
        return "　".join(x for x in ("主キー: " + "・".join(pk) if pk else "", "外部キー: " + "・".join(fk) if fk else "") if x)
    hs = [max(DG.box_need(DG.norm(by[i].get("name")), BW, size=11.5, sub=sub(by[i])) + 6 for i in row) for row in rows]
    # 通り道: 段 r の上の通り道（r-1 と r の間）を使う線の数
    use = [0] * (len(rows) + 1)
    plan = []
    for a, b, lab in sorted(rels, key=lambda t: (row_of[t[0]], col_x[t[0]], col_x[t[1]])):
        ra, rb = row_of[a], row_of[b]
        if rb >= ra:   # 同じ段か下の段を指す（深さの付け方では起きない。循環のとき）: 上の通り道だけ使う
            plan.append((a, b, ra, None))
            use[ra] += 1
            continue
        plan.append((a, b, ra, rb + 1 if ra - rb > 1 else None))
        use[ra] += 1
        if ra - rb > 1:
            use[rb + 1] += 1
    ys, y = [], 32.0
    chan_top = []
    for r in range(len(rows)):
        chan_top.append(y)
        y += 10 + 7 * use[r] if r else 0
        ys.append(y)
        y += hs[r]
    f = DG.Fig("er", doc_id)
    f.text(0, 4, f"ER 図（エンティティ {len(ents)}・関連 {len(rels)}）", size=14, weight=700)
    pos = {i: (col_x[i], ys[row_of[i]]) for i in ids}
    outs = {i: [p for p in plan if p[0] == i] for i in ids}
    ins = {i: sorted([p for p in plan if p[1] == i], key=lambda p: col_x[p[0]]) for i in ids}
    k_used = [0] * (len(rows) + 1)
    gap_used: dict[float, int] = {}
    for p in plan:
        a, b, ra, rmid = p
        ax, ay = pos[a]
        bx, by_ = pos[b]
        # 出る線は箱の左半分、入る線は右半分から（上下の箱の線が同じ縦の位置で続いて見えないように）
        sx = ax + BW * (0.1 + 0.35 * (outs[a].index(p) + 1) / (len(outs[a]) + 1))
        tx = bx + BW * (0.55 + 0.35 * (ins[b].index(p) + 1) / (len(ins[b]) + 1))
        y1 = chan_top[ra] + 8 + 7 * k_used[ra]
        k_used[ra] += 1
        if rmid is None:
            bot = by_ + hs[row_of[b]] if row_of[b] < ra else by_
            pts = [(sx, ay), (sx, y1), (tx, y1), (tx, bot)]
        else:
            y2 = chan_top[rmid] + 8 + 7 * k_used[rmid]
            k_used[rmid] += 1
            gx0 = bx - GX / 2 if bx > X0 else X0 - GX / 2
            n = gap_used.get(gx0, 0)
            gap_used[gx0] = n + 1
            gx = gx0 - 12 + (n % 5) * 6
            pts = [(sx, ay), (sx, y1), (gx, y1), (gx, y2), (tx, y2), (tx, by_ + hs[row_of[b]])]
        f.arrow(pts, color=DG.AC, sw=1.2)
    for i in ids:
        x, yy = pos[i]
        f.box(x, yy, BW, hs[row_of[i]] - 6, DG.norm(by[i].get("name")) or i, sub=sub(by[i]), size=11.5, fill=DG.BG2,
              stroke=DG.AC, href=f"#id-{i}", ref=i)
    W = X0 + max(len(r) for r in rows) * (BW + GX) - GX + 12
    H = y + 14
    H += f.legend(0, H, [("box", "エンティティ（主キーと外部キーの属性）"), ("line", "外部キーの向き（指す側 → 指される側。多 → 1）")], width=W)
    others = sum(max(0, len([a for a in e.get("attributes") or [] if isinstance(a, dict)])
                     - len([a for a in e.get("attributes") or [] if isinstance(a, dict) and (a.get("pk") or DG.norm(a.get("fk")))])) for e in ents)
    if others:
        f.omitted.append(f"キーでない属性 {others} 件")
    return f.wrap(W, H, f"ER 図。エンティティ {len(ents)}、関連 {len(rels)}。指される側を上の段、指す側を下の段に置き、矢印は指される側へ向く。",
                  purpose=purpose, detail=detail, fig_id="fig-er", notes=["上の段ほど、ほかのデータに指される元のデータ（マスタなど）"])


def fig_data_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """データフロー。左に受ける相手（相手 → 本システム）、右に送る相手（本システム → 相手）、真ん中に本システム。
    両向きの相手は左右に 1 つずつ描く。矢印は横一本で、上に IF の名前と頻度。"""
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    m = _model(data)
    ifs = m.items("interfaces") if m else []
    if not ifs:
        return DG.missing("データフロー", "外部 IF の一覧が無い")
    out_kw = ("送る", "出力", "out")
    left = [i for i in ifs if DG.norm(i.get("direction")) not in out_kw]
    right = [i for i in ifs if DG.norm(i.get("direction")) in out_kw]
    PW, GAPW, SW = 200.0, 230.0, 190.0
    sx = PW + GAPW
    W = sx + SW + GAPW + PW
    f = DG.Fig("dflow", doc_id)
    f.text(0, 4, f"データフロー（外部 IF {len(ifs)}）", size=14, weight=700)
    y0 = 40.0

    def column(items, x, inbound):
        y = y0
        for i in items:
            h = max(56.0, DG.box_need(DG.norm(i.get("partner")) or "相手 未定", PW, size=11.5, sub=DG.norm(i.get("method"))) + 4)
            f.box(x, y, PW, h, DG.norm(i.get("partner")) or "相手 未定", sub=DG.norm(i.get("method")), size=11.5, fill=DG.EXTF,
                  stroke=DG.INFO, shape="external", tbd=not DG.norm(i.get("partner")))
            yy = y + h / 2
            lab = DG.norm(i.get("name")) + (f"（{DG.norm(i.get('frequency'))}）" if DG.norm(i.get("frequency")) else "")
            if inbound:
                f.arrow([(x + PW, yy), (sx, yy)], color=DG.INFO, sw=1.4)
                f.text(x + PW + 8, yy - 18, lab, size=10, width=GAPW - 16, fill=DG.T)
            else:
                f.arrow([(sx + SW, yy), (x, yy)], color=DG.INFO, sw=1.4)
                f.text(sx + SW + 8, yy - 18, lab, size=10, width=GAPW - 16, fill=DG.T)
            y += h + 26
        return y
    yl = column(left, 0.0, True)
    yr = column(right, sx + SW + GAPW, False)
    bottom = max(yl, yr, y0 + 80) - 26
    ents = []
    for i in ifs:
        for fl in i.get("fields") or []:
            if isinstance(fl, dict) and DG.norm(fl.get("to")):
                ents.append(DG.norm(fl["to"]).split(".")[0])
    sub = "使うデータ: " + "・".join(dict.fromkeys(ents)) if ents else ""
    f.box(sx, y0, SW, bottom - y0, "本システム", sub=sub, size=12.5, fill=DG.SYSF, stroke=DG.AC, sw=1.8)
    H = bottom + 20
    H += f.legend(0, H, [("ext", "外部の相手"), ("sys", "本システム"), ("line", "データの流れ（上に IF の名前と頻度）")], width=W)
    return f.wrap(W, H, f"データフロー。外部 IF {len(ifs)}。左から入り、右へ出る。", purpose=purpose, detail=detail, fig_id="fig-data-flow")


KINDS = {
    "design_screen_flow": ("画面遷移図", fig_design_screen_flow, ("_design",)),
    "er": ("ER 図", fig_er, ("_design",)),
    "data_flow": ("データフロー", fig_data_flow, ("_design",)),
}
