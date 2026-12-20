"""design_figs — 基本設計の一覧の図（オーナー指摘 2026-12-20）。tools/diagrams.py の KINDS に足す（diagrams の末尾で登録）。

- design_screen_flow: 画面遷移図（画面一覧 DOC-D13）。設計の画面一覧の next で結ぶ。並べ方は要件の想定の遷移図と同じ（tools/req_model.py）
- er: 論理 ER 図（基本設計のエンティティ一覧 DOC-D17。論理データモデル）。エンティティ・関連（線の端に多重度）・主キーまで。
  エンティティが ER_ONE を超えると主題領域ごとに分ける
- er_physical: 物理 ER 図（詳細設計のテーブル一覧 DOC-D19。物理データモデル）。主題領域ごとに 1 枚。テーブルと列（型・PK・FK）と外部キー。
  ほかの主題領域のテーブルは枠の外の破線の箱で置く（数百のテーブルでも 1 枚に詰めない）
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


def _rel_pairs(m) -> list[tuple[str, str, str, str, str]]:
    """外部キーの関連 (指す側の ID, 指される側の ID, 属性の名前, 指す側の多重度, 指される側の多重度)。"""
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    out = []
    for e in m.entities:
        for a in e.get("attributes") or []:
            if isinstance(a, dict) and DG.norm(a.get("fk")):
                en = DG.norm(a["fk"]).split(".")[0]
                tgt = m.entity(en)
                if tgt is not None:
                    mine, theirs = m.multiplicity(e, a)
                    out.append((DG.norm(e.get("id")), DG.norm(tgt.get("id")), DG.norm(a.get("name")), mine, theirs))
    return out


ER_ONE = 30   # 論理 ER 図を 1 枚に描くエンティティの数の上限。超えたら主題領域ごとに分ける（数百でも読めるように）


def er_targets(kind: str, data: dict) -> list:
    """章の図の of が無いときに描く単位。物理 ER 図は主題領域ごと、論理 ER 図は多ければ主題領域ごと（render が使う）。"""
    m = _model(data)
    if not m or not m.entities:
        return [None]
    areas = m.data_areas()
    if kind == "er" and (len(m.entities) <= ER_ONE or len(areas) < 2):
        return [None]
    return [a[0] or "その他" for a in areas] if len(areas) > 1 else [None]


def _er_layout(f, DG, ids, by, rels, sub_of, head_of, ext: set, *, logical: bool):
    """ER 図の配置と線。指される側（親）を上の段、指す側（子）を下の段（段は外部キーをたどった深さ）。
    矢印は子の箱の上の辺 → 段の間の通り道 → （段を飛ぶときは列の間の縦の通り道）→ 親の箱の下の辺。箱を横切らない。
    線の端に多重度（子の側・親の側）。ext は枠の外の主題領域の箱（破線）。返り値は (幅, 下の端)。"""
    parents = {i: [b for a, b, *_ in rels if a == i] for i in ids}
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
        layer.sort(key=lambda i: (sum(col_x.get(p, 0) for p in parents[i]) / max(1, len(parents[i])), i))
        for k in range(0, len(layer), NCOL):
            rows.append(layer[k:k + NCOL])
            for j, i in enumerate(layer[k:k + NCOL]):
                col_x[i] = X0 + j * (BW + GX)
    row_of = {i: r for r, row in enumerate(rows) for i in row}

    def need(i):
        if logical or i in ext:
            return DG.box_need(head_of(i), BW, size=11.5, sub=sub_of(i)) + 6
        return DG.box_need(head_of(i), BW, size=11.5) + sum(DG.text_h(ln, BW - 14, 9.5, lh=1.5) for ln in sub_of(i)) + 10
    hs = [max(need(i) for i in row) for row in rows]
    use = [0] * (len(rows) + 1)
    plan = []
    for r_ in sorted(rels, key=lambda t: (row_of[t[0]], col_x[t[0]], col_x[t[1]])):
        a, b = r_[0], r_[1]
        ra, rb = row_of[a], row_of[b]
        if rb >= ra:
            plan.append((r_, ra, None))
            use[ra] += 1
            continue
        plan.append((r_, ra, rb + 1 if ra - rb > 1 else None))
        use[ra] += 1
        if ra - rb > 1:
            use[rb + 1] += 1
    ys, y = [], 32.0
    chan_top = []
    for r in range(len(rows)):
        chan_top.append(y)
        y += 18 + 7 * use[r] if r else 0
        ys.append(y)
        y += hs[r]
    pos = {i: (col_x[i], ys[row_of[i]]) for i in ids}
    outs = {i: [p for p in plan if p[0][0] == i] for i in ids}
    ins = {i: sorted([p for p in plan if p[0][1] == i], key=lambda p: col_x[p[0][0]]) for i in ids}
    k_used = [0] * (len(rows) + 1)
    gap_used: dict[float, int] = {}
    for p in plan:
        (a, b, _lab, mine, theirs), ra, rmid = p
        ax, ay = pos[a]
        bx, by_ = pos[b]
        sx = ax + BW * (0.1 + 0.35 * (outs[a].index(p) + 1) / (len(outs[a]) + 1))
        tx = bx + BW * (0.55 + 0.35 * (ins[b].index(p) + 1) / (len(ins[b]) + 1))
        y1 = chan_top[ra] + 8 + 7 * k_used[ra]
        k_used[ra] += 1
        bot = by_ + hs[row_of[b]] - 6 if row_of[b] < ra else by_
        if rmid is None:
            pts = [(sx, ay), (sx, y1), (tx, y1), (tx, bot)]
        else:
            y2 = chan_top[rmid] + 8 + 7 * k_used[rmid]
            k_used[rmid] += 1
            gx0 = bx - GX / 2 if bx > X0 else X0 - GX / 2
            n = gap_used.get(gx0, 0)
            gap_used[gx0] = n + 1
            gx = gx0 - 12 + (n % 5) * 6
            pts = [(sx, ay), (sx, y1), (gx, y1), (gx, y2), (tx, y2), (tx, bot)]
        f.arrow(pts, color=DG.AC, sw=1.2)
        f.text(sx + 3, ay - 13, mine, size=9, fill=DG.M)          # 指す側の多重度
        f.text(tx + 3, bot + (2 if row_of[b] < ra else -13), theirs, size=9, fill=DG.M)   # 指される側の多重度
    for i in ids:
        x, yy = pos[i]
        h = hs[row_of[i]] - 6
        if i in ext:
            f.box(x, yy, BW, h, head_of(i), sub=sub_of(i), size=11, fill=DG.BG, stroke=DG.BD2, dash=True, shadow=False)
        elif logical:
            f.box(x, yy, BW, h, head_of(i), sub=sub_of(i), size=11.5, fill=DG.BG2, stroke=DG.AC, href=f"#id-{i}", ref=i)
        else:
            f.add(f'<a href="#id-{i}">')
            f.add(DG.rect(x, yy, BW, h, fill=DG.BG2, stroke=DG.AC))
            th = f.text(x + BW / 2, yy + 5, head_of(i), size=11.5, weight=700, anchor="middle", width=(BW - 14) * 0.92)
            f.add(f'<line x1="{x:.1f}" y1="{yy + th + 8:.1f}" x2="{x + BW:.1f}" y2="{yy + th + 8:.1f}" stroke="{DG.AC}" stroke-width="0.8"/>')
            ly = yy + th + 11
            for ln in sub_of(i):
                ly += f.text(x + 8, ly, ln, size=9.5, width=BW - 14, fill=DG.T, lh=1.5)   # 行の間を空け、下線（order_no の _）が次の行に隠れないように
            f.add("</a>")
    W = X0 + max(len(r) for r in rows) * (BW + GX) - GX + 12
    return W, y


def fig_er(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """論理 ER 図（基本設計のエンティティ一覧）。エンティティ・関連（多重度）・主キーまで。属性の型と桁は詳細設計のテーブル定義書。
    エンティティが ER_ONE を超えると主題領域ごとに分けて描く（of = 主題領域。枠の外の相手は破線の箱）。"""
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    m = _model(data)
    if not m or not m.entities:
        return DG.missing("論理 ER 図", "エンティティの定義が無い")
    return _er(DG, m, of, logical=True, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_er_physical(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """物理 ER 図（詳細設計のテーブル一覧）。主題領域ごとに 1 枚（of）。テーブルと列（主キー・外部キー・型）と外部キー。"""
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    m = _model(data)
    if not m or not m.entities:
        return DG.missing("物理 ER 図", "エンティティの定義が無い")
    return _er(DG, m, of, logical=False, doc_id=doc_id, purpose=purpose, detail=detail)


def _er(DG, m, of, *, logical: bool, doc_id: str, purpose, detail) -> str:
    title = "論理 ER 図" if logical else "物理 ER 図"
    area = None
    if of:
        area = next((a for a in m.data_areas() if (a[0] or "その他") == str(of)), None)
    inside = [e for e in m.entities if area is None or m.area_of(e) == area]
    in_ids = {DG.norm(e.get("id")) for e in inside}
    allrels = [r for r in _rel_pairs(m) if r[0] != r[1]]
    rels = [r for r in allrels if r[0] in in_ids or r[1] in in_ids]
    ext_ids = [i for i in dict.fromkeys(x for r in rels for x in r[:2]) if i not in in_ids]
    ids = [DG.norm(e.get("id")) for e in inside] + ext_ids
    by = {DG.norm(e.get("id")): e for e in m.entities}

    def phys(x):   # 表と列の物理名は読み手の言葉に言い換えない（items → 項目 のように変わらないように）
        return f"\ue004{x}\ue005" if x else ""

    def head(i):
        e = by[i]
        if logical:
            return DG.norm(e.get("name"))
        tbl = phys(DG.norm(e.get("table"))) or DG.norm(e.get("name"))
        return tbl if i in ext_ids else f"{tbl}（{DG.norm(e.get('name'))}）"

    def sub(i):
        e = by[i]
        at = [a for a in e.get("attributes") or [] if isinstance(a, dict)]
        if i in ext_ids:
            return f"{m.area_of(e)[1]}の" + ("エンティティ" if logical else "テーブル")
        if logical:
            pk = [DG.norm(a.get("name")) for a in at if a.get("pk")]
            return "主キー: " + "・".join(pk) if pk else ""
        out = []
        for a in at:
            mark = "・".join(x for x in ("PK" if a.get("pk") else "", "FK" if DG.norm(a.get("fk")) else "") if x)
            col = phys(DG.norm(a.get("column"))) or DG.norm(a.get("name"))
            out.append(f"{mark + ' ' if mark else ''}{col}: {phys(DG.norm(a.get('type')))}")
        return out
    f = DG.Fig("er", doc_id)
    noun = "エンティティ" if logical else "テーブル"
    head_txt = f"{title}（{area[1] + '・' if area else ''}{noun} {len(inside)}・関連 {len(rels)}）"
    f.text(0, 4, head_txt, size=14, weight=700)
    W, y = _er_layout(f, DG, ids, by, rels, sub, head, set(ext_ids), logical=logical)
    H = y + 14
    leg = [("box", "エンティティ（主キー）" if logical else "テーブル（列: 型。PK は主キー、FK は外部キー）"),
           ("line", "外部キーの向き（指す側 → 指される側）。線の端は多重度（多・1・0..1）")]
    if ext_ids:
        leg.append(("out", f"ほかの主題領域の{noun}（その領域の図にある）"))
    H += f.legend(0, H, leg, width=W)
    notes = []
    if not logical:   # 共通の列は全テーブルに付くので箱に並べない（データ設計の標準。テーブル定義書の列のシートにある）
        import data_std
        std = data_std.load_standard()
        com = [DG.norm(c.get("name")) for c in std.get("common_columns") or [] if isinstance(c, dict)]
        if com:
            notes.append(f"どのテーブルにも付く共通の列 {len(com)} 個（{'・'.join(com)}）は箱に描いていない（テーブル定義書の列のシートにある）")
        nh = sum(1 for e in inside if data_std.history_table(e, std))
        if nh:
            notes.append(f"履歴テーブル {nh} 個は図に描いていない（テーブル一覧の元のテーブルの次の行にある）")
    if logical:
        others = sum(len([a for a in e.get("attributes") or [] if isinstance(a, dict) and not a.get("pk")]) for e in inside)
        if others:
            notes.append(f"主キーでない属性 {others} 件は図に描いていない（列・型・桁は詳細設計のテーブル定義書）")
    fid = "fig-er" if logical else "fig-er-physical"
    if area:
        fid += "-" + (area[0] or "other")
    return f.wrap(W, H, f"{head_txt}。指される側を上の段、指す側を下の段に置き、矢印は指される側へ向く。",
                  purpose=purpose, detail=detail, fig_id=fid,
                  notes=notes + ["上の段ほど、ほかのデータに指される元のデータ（マスタなど）"])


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
    "er": ("論理 ER 図", fig_er, ("_design",)),
    "er_physical": ("物理 ER 図", fig_er_physical, ("_design",)),
    "data_flow": ("データフロー", fig_data_flow, ("_design",)),
}
