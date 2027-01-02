"""design_figs — 基本設計の一覧の図（オーナー指摘 2026-12-20）。tools/diagrams.py の KINDS に足す（diagrams の末尾で登録）。

- design_screen_flow: 画面遷移図（画面一覧 DOC-D13）。設計の画面一覧の next で結ぶ。並べ方は要件の想定の遷移図と同じ（tools/req_model.py）
- er: 論理 ER 図（基本設計のエンティティ一覧 DOC-D17。論理データモデル）。主題領域ごと。主キー・外部キー・必須の項目と、線の端の多重度
- er_physical: 物理 ER 図（詳細設計のテーブル一覧 DOC-D19。物理データモデル）。主題領域ごと。全部の列の論理名・物理名・型
  ER 図の描き方（IE 記法・配置・頁分け）は tools/er_diagram.py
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
    subs = {i: "［" + (DG.SCREEN_TYPE_MARK.get(RM.stype(by[i]), RM.stype(by[i])) or "種類 未定") + "］" for i in ids}
    # 長い名前の箱が下の箱に重ならない高さ
    bh = max([BH + 8, *(DG.box_need(by[i]["name"] or i, BW, size=11, sub=subs[i]) for i in ids)])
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
        box, routes = RM.flow_routes(grid, es, bw=BW, bh=bh, gx=GX, gy=GY, x0=0, y0=y)
        for r in routes:
            if r["back"] or not r["pts"]:
                n_back += r["back"]
                continue
            f.arrow(r["pts"], color=DG.AC, sw=1.2)
        for i, (x, yy) in box.items():
            ty = RM.stype(by[i])
            f.box(x, yy, BW, bh, by[i]["name"] or i, sub=subs[i], size=11,
                  fill=DG.SYSF if ty in RM.HUB_TYPES else DG.BG2, stroke=DG.AC, href=f"#id-{i}", ref=i,
                  sw=1.6 if ty in RM.HUB_TYPES else 1.3)
        ncol = max(c for c, _ in grid.values()) + 1
        nrow = max(r_ for _, r_ in grid.values()) + 1
        W = max(W, ncol * (BW + GX) - GX)
        y += GY + nrow * (bh + GY) + 10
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


def er_targets(kind: str, data: dict) -> list:
    """章の図の of が無いときに描く単位: 論理も物理も主題領域ごと（render が使う）。"""
    m = _model(data)
    if not m or not m.entities:
        return [None]
    return [a[0] or "その他" for a in m.data_areas()]


def fig_er(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """論理 ER 図（基本設計のエンティティ一覧）。主キー・外部キー・必須の項目と、線の端の多重度（tools/er_diagram.py）。"""
    return _er(data, "論理 ER 図", "fig-er", False, doc_id, of, purpose, detail)


def fig_er_physical(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """物理 ER 図（詳細設計のテーブル一覧）。全部の列を、論理名・物理名・データベースの型で並べる（tools/er_diagram.py）。"""
    return _er(data, "物理 ER 図", "fig-er-physical", True, doc_id, of, purpose, detail)


def _er(data, title: str, fid: str, physical: bool, doc_id: str, of, purpose, detail) -> str:
    """主題領域 of の図（無ければ全部の主題領域）。1 頁に入らない主題領域は、頁ごとに 1 つの図。"""
    import diagrams as DG  # 循環を避けて中で（diagrams の末尾がこの KINDS を読む）
    import er_diagram as ER
    m = _model(data)
    if not m or not m.entities:
        return DG.missing(title, "エンティティの定義が無い")
    out = []
    for aid, name in m.data_areas():
        if of and (aid or "その他") != str(of):
            continue
        for p in ER.area_pages(m, aid, physical=physical):
            no = f"（{p.no}/{p.of}）" if p.of > 1 else ""
            body, w, h = ER.svg(p, f"{title}　{name}{no}")
            n = sum(1 for b in p.boxes.values() if b["inner"])
            label = f"{title} {name}{no}。{'テーブル' if physical else 'エンティティ'} {n}、関連 {len(p.lines)}。線の端の記号が件数、実線が依存、破線が参照。"
            out.append(DG.svg_wrap(w, h, label, body, f"{doc_id}er{next(DG._seq)}", min_w=int(w * 0.75), purpose=purpose, notes=[f"詳細は{detail}"] if detail else [],
                                   fig_id=f"{fid}-{aid or 'other'}" + (f"-{p.no}" if p.no > 1 else "")))
    return "".join(out) or DG.missing(title, "主題領域にエンティティが無い")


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
