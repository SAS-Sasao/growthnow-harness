"""状態遷移図（業務の対象ごとに 1 枚）。

図の形: 状態の箱は 1 つずつ・始まりは黒丸・終わりは二重丸・矢印にきっかけと［条件］（UML 2.5.1 の状態機械の図）。
上の段に普段の流れ、下の段に脇道。計算は tools/state_fig.py の 1 か所で、スライド（render_slides）と HTML（diagrams）が同じ座標を描く。
ここでは道具の検査（problems）に頼らず、座標から数え直して確かめる。
"""
import itertools
import pathlib
import random
import re

import pytest
import yaml
from pptx import Presentation

import diagrams as dg
import line_breaks as LB
import render_slides as rs
import req_model as RM
import spec_check
import state_fig as SF

W, H = 12.33, 4.15   # スライドの図の広さ（inch）
START = "（始まり）"


def doc(*bps):
    return {"processes": [dict({"id": f"BP-{i:02d}", "name": f"業務{i}"}, states=st) for i, st in enumerate(bps, 1)]}


def st(order, trs, of="受注", main=None):
    out = {"of": of, "order": order,
           "transitions": [dict(zip(("from", "to", "trigger", "when", "label"), t)) if isinstance(t, tuple) else t for t in trs]}
    out["transitions"] = [{k: v for k, v in t.items() if v} for t in out["transitions"]]
    return dict(out, main_path=main) if main else out


ORDER9 = ["登録", "保留", "確定", "出荷指示済", "一部出荷", "出荷確定", "請求確定", "返品確定", "取り消し"]
MAIN9 = ["登録", "確定", "出荷指示済", "出荷確定", "請求確定"]
TRS9 = [(START, "登録", "画面・Web・EDI で登録"), ("登録", "確定", "登録時の確認", "通る"), ("登録", "保留", "登録時の確認", "与信の超過・マスタに無い"),
        ("保留", "確定", "与信の超過を承認した"), ("保留", "登録", "マスタを直して登録し直した"), ("保留", "取り消し", "確定の前に取り消した"),
        ("確定", "保留", "変更して確認", "通らない"), ("確定", "取り消し", "指示の前に取り消した"), ("確定", "出荷指示済", "出荷指示を送った"),
        ("出荷指示済", "出荷確定", "実績を受けた", "同じ数量"), ("出荷指示済", "一部出荷", "実績を受けた", "少ない"),
        ("一部出荷", "出荷確定", "残りの実績を受け取った"), ("出荷確定", "請求確定", "締めで請求書に載せた"),
        ("請求確定", "出荷確定", "請求書を取り消し、請求から外した"), ("出荷確定", "返品確定", "返品を登録した"),
        ("請求確定", "返品確定", "請求の後に返品を登録した")]
# 矢印の字が長く、広い箱では 1 枚に入らない形
TRS_LONG = [(START, "登録", "担当者が画面から登録する・取引先が Web で注文を出す・EDI の注文のデータを取り込む"),
            ("登録", "確定", "登録の時に確かめる", "通る"), ("登録", "保留", "登録の時に確かめる", "与信の限度を超える／マスタに無いものを含む"),
            ("保留", "確定", "与信の超過を承認した"), ("保留", "登録", "マスタに無いものを直して登録し直した"), ("保留", "取り消し", "確定の前に取り消した"),
            ("確定", "保留", "数量・商品を変えて確かめ直した", "販売の許可か与信の確かめが通らない"), ("確定", "取り消し", "出荷の指示を送る前に取り消した"),
            ("確定", "出荷指示済", "出荷の指示を送った"), ("出荷指示済", "出荷確定", "出荷の実績を受け取った", "同じ数量"),
            ("出荷指示済", "一部出荷", "出荷の実績を受け取った", "少ない"), ("一部出荷", "出荷確定", "残りの出荷の実績を受け取った"),
            ("出荷確定", "請求確定", "締めで請求書に載せた"), ("請求確定", "出荷確定", "請求書を取り消し、出し直すため請求から外した"),
            ("出荷確定", "返品確定", "取引先からの返品を元の受注に結び付けて登録した"), ("請求確定", "返品確定", "請求の後の返品を登録した")]
SHUBETSU = "受付 審査 見積 契約 発注 入荷 検品 保管 引当 梱包 出荷 配送 納品 検収 請求 入金 完了".split()


def big(n_main, n_side, extra=0):
    """普段の流れ n_main・脇道 n_side の対象。脇道はどれも普段の流れから入り、半分は戻る。"""
    main = [f"{SHUBETSU[i % len(SHUBETSU)]}{'' if i < len(SHUBETSU) else i}済" for i in range(n_main)]
    side = [f"{'保留 差戻 中止 再審査 欠品 返品 破損 停止 取消 期限切れ'.split()[i % 10]}{'' if i < 10 else i}" for i in range(n_side)]
    trs = [(START, main[0], "申し込みを受けた")] + [(a, b, f"{a[:-1]}を終えた") for a, b in zip(main, main[1:])]
    for i, s in enumerate(side):
        m = main[i * n_main // n_side]
        trs.append((m, s, "確認した", "通らない"))
        if i % 2 == 0:
            trs.append((s, m, "直して出し直した"))
    back = [(i + d, i) for d in (2, 3) for i in range(n_main - d)]
    trs += [(main[a], main[b], "やり直しになった") for a, b in back[:extra]]
    return st(main + side, trs, main=main)


LONG = "医療機関の担当者が預託在庫の棚でバーコードを読み取り、数量とロット番号を確かめてから登録の釦を押した"
ORDER13 = ["登録", "保留", "確定", "出荷指示済", "一部出荷", "出荷確定", "検収済", "請求確定", "督促中", "入金済", "返品確定", "返金済", "取り消し"]
MAIN13 = ["登録", "確定", "出荷指示済", "出荷確定", "検収済", "請求確定", "入金済"]
# 段階 2 の「返金済」「返品確定」へ、段階 1 の「取り消し」「一部出荷」からも移る
TRS13 = [t for t in TRS9 if t[:2] != ("出荷確定", "請求確定")] + [
    ("出荷確定", "検収済", "検収を受けた"), ("検収済", "請求確定", "締めで請求書に載せた"), ("請求確定", "入金済", "入金を消し込んだ"),
    ("請求確定", "督促中", "支払の期限を過ぎた"), ("督促中", "入金済", "遅れた入金を消し込んだ"), ("返品確定", "返金済", "返金した"),
    ("入金済", "返品確定", "入金の後の返品を登録した"), ("取り消し", "返金済", "前受け金を返した"), ("一部出荷", "返品確定", "返品を登録した")]
CASES = {
    "段階をまたぐ": st(ORDER13, TRS13, main=MAIN13),
    "3つ": st(["締め確定", "発行確定", "取り消し"], [(START, "締め確定", "締め日に締めた"), ("締め確定", "発行確定", "請求書を出し、発行の知らせを送った"),
              ("締め確定", "取り消し", "発行の前に誤りが見つかった"), ("発行確定", "取り消し", "発行の後に誤りが見つかった")], main=["締め確定", "発行確定"]),
    "9つ_欄あり": st(ORDER9, TRS9, main=MAIN9),
    "9つ_欄なし": st(ORDER9, TRS9),
    "12_18": big(6, 6, 3),
    "普段の流れだけ12": st([f"{x}済" for x in SHUBETSU[:12]], [(START, "受付済", "受けた")] + [(f"{a}済", f"{b}済", f"{a}を終えた") for a, b in zip(SHUBETSU, SHUBETSU[1:12])],
                     main=[f"{x}済" for x in SHUBETSU[:12]]),
    "脇道ばかり": st(["受付"] + [f"保留{i}" for i in range(9)], [("受付", f"保留{i}", f"理由{i}が見つかった") for i in range(9)], main=["受付"]),
    "戻る矢印": st(["入力", "確認", "確定"], [("入力", "確認", "確かめた"), ("確認", "確定", "承認した"), ("確定", "確認", "承認を取り消した"), ("確定", "入力", "最初からやり直した"),
                                 ("確認", "入力", "差し戻した")], main=["入力", "確認", "確定"]),
    "同じ所へ2本": st(["登録", "確定", "保留"], [("登録", "確定", "画面で承認した"), ("登録", "確定", "期限が来て自動で承認した"), ("登録", "確定", "電話で承認を受けた"),
                                  ("登録", "保留", "与信を超えた"), ("登録", "保留", "マスタに無い品だった"), ("保留", "確定", "承認した")], main=["登録", "確定"]),
    "自分へ戻る": st(["請求対象", "請求確定", "取り消し"], [("請求対象", "請求対象", "締めの前に訂正した"), ("請求対象", "請求確定", "締めた"), ("請求対象", "取り消し", "取り消した"),
                                        ("取り消し", "取り消し", "理由を直した")], main=["請求対象", "請求確定"]),
    "終わり0": st(["稼働", "停止"], [("稼働", "停止", "止めた"), ("停止", "稼働", "動かした")], main=["稼働", "停止"]),
    "終わり3": st(["受付", "完了", "取消", "却下"], [(START, "受付", "受けた"), ("受付", "完了", "終えた"), ("受付", "取消", "取り消した"), ("受付", "却下", "断った")], main=["受付", "完了"]),
    "始まり2": st(["受付", "確定", "仮受付"], [(START, "受付", "画面で受けた"), (START, "受付", "電話で受けた"), (START, "仮受付", "夜間に受けた"), ("仮受付", "受付", "朝に確かめた"),
                                 ("受付", "確定", "確かめた")], main=["受付", "確定"]),
    "脇道どうし": st(["受付", "完了", "保留", "調査", "中止"], [("受付", "完了", "終えた"), ("受付", "保留", "止めた"), ("保留", "調査", "調べ始めた"), ("調査", "保留", "調べ直しになった"),
                                          ("調査", "中止", "やめた"), ("保留", "中止", "取り下げた"), ("中止", "受付", "受け直した")], main=["受付", "完了"]),
    "長い字": st(["入力", "確認", "確定", "取り消し"], [(START, "入力", LONG), ("入力", "確認", LONG), ("確認", "確定", LONG), ("入力", "取り消し", LONG), ("確認", "取り消し", LONG),
                                       ("確定", "確認", LONG)], main=["入力", "確認", "確定"]),
    "27_48": big(15, 12, 15),
    "27_欄なし": {k: v for k, v in big(15, 12, 15).items() if k != "main_path"},
}


def model(s):
    [m] = SF.subjects(doc(s))
    return m


def rects(sh):
    return [("箱 " + b["state"], b["x"], b["y"], b["w"], b["h"]) for b in sh["boxes"]]


def texts(sh):
    return [("字 " + "".join(t["lines"]), t["x"], t["y"], t["w"], t["h"]) for t in sh["labels"]]


def hits(sh):
    """線が箱・字にかかる所、箱と字・字どうし・箱どうしの重なり、図の外。座標から数える。"""
    out, eps = [], 0.004
    things = rects(sh) + texts(sh)
    for ln in sh["lines"]:
        for (x0, y0), (x1, y1) in zip(ln["pts"], ln["pts"][1:]):
            assert abs(x0 - x1) < 1e-6 or abs(y0 - y1) < 1e-6, f"斜めの線 {ln}"
            for n, x, y, w, h in things:
                if min(x0, x1) < x + w - eps and max(x0, x1) > x + eps and min(y0, y1) < y + h - eps and max(y0, y1) > y + eps:
                    out.append(f"線 {ln['from']}→{ln['to']} が {n}")
    for (n, x, y, w, h), (n2, x2, y2, w2, h2) in itertools.combinations(things, 2):
        if x < x2 + w2 - eps and x2 < x + w - eps and y < y2 + h2 - eps and y2 < y + h - eps:
            out.append(f"{n} と {n2}")
    for n, x, y, w, h in things:
        if x < -eps or y < -eps or x + w > W + eps or y + h > H + eps:
            out.append(f"外 {n} {x:.2f},{y:.2f},{w:.2f},{h:.2f}")
    return out


def overlaps(sh):
    """別々の矢印が同じ所を重なって走る（どちらの線か分からなくなる）。"""
    segs = [(ln, a, b) for ln in sh["lines"] for a, b in zip(ln["pts"], ln["pts"][1:])]
    out = []
    for (l1, a, b), (l2, c, d) in itertools.combinations(segs, 2):
        if l1 is l2:
            continue
        for i in (0, 1):
            j = 1 - i
            if abs(a[i] - b[i]) < 1e-6 and abs(c[i] - d[i]) < 1e-6 and abs(a[i] - c[i]) < 0.04:
                if min(max(a[j], b[j]), max(c[j], d[j])) - max(min(a[j], b[j]), min(c[j], d[j])) > 0.02:
                    out.append(f"{l1['from']}→{l1['to']} と {l2['from']}→{l2['to']}")
    return out


def flat(x):
    return re.sub(r"\s+", "", "".join(x) if isinstance(x, list) else str(x))


def whole_text(m, shs):
    """原本の状態の名前と矢印の字のうち、全文が枚に出ていない物（図なら箱と矢印の字、表の枚なら行）。"""
    body = [x for x in shs if x["kind"] != "overview"]
    table = [r for x in body for r in x.get("rows", [])]
    names = {flat(b["lines"]) for x in body for b in x["boxes"]} | {flat(c) for r in table for c in r[:2]}
    said = {t["id"]: flat(t["lines"]) for x in body for t in x["labels"]}
    out = [s for s in m["order"] if not any(flat(s) in n for n in names)]
    if table:
        rows_ = [flat("".join(r[2:])) for r in table]
        return out + [e["text"] for e in m["edges"] if not any(all(flat(p) in r for p in re.split(r"[［］]", e["text"]) if p) for r in rows_)]
    out += [e["text"] for e in m["edges"] if said.get(e["id"], "") != flat(e["text"])]
    return out + [x for x in said.values() if "続きは表" in x or "…" in x]


NAME = "出荷の指示を倉庫へ送る前に数量と届け先を確かめ直している状態の受注で承認を待つものである"


def edge_case(loops, length, fan):
    """自分へ戻る矢印 loops 本・length 字の名前・fan 個への分岐を持つ対象。"""
    a = NAME[:length]
    side = [f"保留{i}" for i in range(fan)]
    trs = [(START, a, "受けた"), (a, "確定", "確かめた"), ("確定", "完了", "終えた")]
    trs += [(a, a, t) for t in ["明細を直した", "端数を直した", "宛名を直した", "届け先の部署を直した"][:loops]]
    trs += [(a, x, f"理由{i}が見つかった") for i, x in enumerate(side)]
    return st([a, "確定", "完了"] + side, trs, main=[a, "確定", "完了"])


@pytest.mark.parametrize("name", CASES)
def test_矢印の数は原本の遷移の数_箱は1つずつ_線は箱と字にかからない(name):
    s = CASES[name]
    m = model(s)
    shs = SF.sheets(m, W, H)
    body = [x for x in shs if x["kind"] != "overview"]
    drawn = [(ln["from"], ln["to"]) for x in body for ln in x["lines"] if ln["count"]]
    want = [(t["from"], t["to"]) for t in s["transitions"]]
    assert sorted(drawn) == sorted(want)
    own = [b["state"] for x in body for b in x["boxes"] if b["role"] != "ghost"]
    assert sorted(own) == sorted(s["order"])   # 全部の枚を合わせても、状態の箱は 1 つずつ（ほかの段階の状態は破線の箱）
    for x in shs:
        names = [b["state"] for b in x["boxes"]]
        assert len(names) == len(set(names))
        assert hits(x) == [] and overlaps(x) == []
        assert all(t["pt"] >= 10 for t in x["labels"]) and all(b["pt"] >= 10 for b in x["boxes"])
        assert SF.problems(x) == []


@pytest.mark.parametrize("name", CASES)
def test_矢印の端は箱の辺に付き_字は自分の矢印のそばにある(name):
    for sh in SF.sheets(model(CASES[name]), W, H):
        box = {b["state"]: b for b in sh["boxes"]}

        def on(p, b):
            x, y = p
            dx = min(abs(x - b["x"]), abs(x - b["x"] - b["w"]))
            dy = min(abs(y - b["y"]), abs(y - b["y"] - b["h"]))
            inx, iny = b["x"] - 0.01 <= x <= b["x"] + b["w"] + 0.01, b["y"] - 0.01 <= y <= b["y"] + b["h"] + 0.01
            return inx and iny and min(dx, dy) < 0.01
        for ln in sh["lines"]:
            if ln["from"] in box:
                assert on(ln["pts"][0], box[ln["from"]]), ln
            if ln["to"] in box:
                assert on(ln["pts"][-1], box[ln["to"]]), ln
        by = {ln["id"]: ln for ln in sh["lines"]}
        for t in sh["labels"]:
            segs = zip(by[t["id"]]["pts"], by[t["id"]]["pts"][1:])

            def gap(a, b):
                dx = max(t["x"] - max(a[0], b[0]), min(a[0], b[0]) - t["x"] - t["w"], 0)
                dy = max(t["y"] - max(a[1], b[1]), min(a[1], b[1]) - t["y"] - t["h"], 0)
                return max(dx, dy)
            assert min(gap(a, b) for a, b in segs) < 0.3, t


def test_普段の流れは上の段に左から並び_脇道は下の段():
    [sh] = SF.sheets(model(CASES["9つ_欄あり"]), W, H)
    box = {b["state"]: b for b in sh["boxes"]}
    assert [box[s]["role"] for s in MAIN9] == ["main"] * 5
    xs = [box[s]["x"] for s in MAIN9]
    assert xs == sorted(xs) and len({round(box[s]["y"], 3) for s in MAIN9}) == 1
    side = [s for s in ORDER9 if s not in MAIN9]
    assert all(box[s]["role"] == "side" and box[s]["y"] > box["登録"]["y"] + box["登録"]["h"] for s in side)
    assert sum(ln["main"] for ln in sh["lines"]) == 5   # 始まりから請求確定までの 5 本が太い線
    assert {(k["kind"], k["state"]) for k in sh["marks"]} == {("start", "登録"), ("end", "返品確定"), ("end", "取り消し")}
    assert "［与信の超過・" in "".join(x for t in sh["labels"] for x in t["lines"])


def test_箱の状態の名前は語の途中で折らない():
    """矢印の字が長くて箱を狭くするときも、「出荷指示済」を「出荷指／示済」に折らない。1 行で入る幅なら 1 行で置く。"""
    for trs in (TRS9, TRS_LONG):
        m = SF.subjects(doc(st(ORDER9, trs, main=MAIN9)))[0]
        for sh in SF.sheets(m, W, H):
            assert sh["kind"] == "whole"
            assert {b["state"]: tuple(b["lines"]) for b in sh["boxes"]} == {s: (s,) for s in ORDER9}


def test_名前を_1_行で置くと入らないときは_折って_1_枚に収める():
    """5 字の状態が 10 個並ぶと、1 行の箱では横に入らない。図を分けずに、名前を折って 1 枚に収める。"""
    main = [f"{a}{b}済" for a, b in zip("受付 審査 見積 契約 発注 入荷 検品 引当 出荷 請求".split(), "登録 完了 提出 締結 送信 受領 合格 完了 確定 確定".split())]
    m = SF.subjects(doc(st(main, [(START, main[0], "申し込みを受けた")] + [(a, b, "次へ進めた") for a, b in zip(main, main[1:])], main=main)))[0]
    sh, = SF.sheets(m, W, H)
    assert sh["kind"] == "whole" and SF.problems(sh) == []
    assert all("".join(b["lines"]) == b["state"] for b in sh["boxes"]) and any(len(b["lines"]) > 1 for b in sh["boxes"])


def test_欄が無ければ推して_推したことを知らせる():
    m = model(CASES["9つ_欄なし"])
    assert m["main"] == MAIN9 and m["main_from"] == "推定"
    assert any("普段の流れ" in n["text"] and n["kind"] == "推定" for n in m["notes"])
    m2 = model(CASES["9つ_欄あり"])
    assert m2["main_from"] == "記載" and not [n for n in m2["notes"] if n["kind"] == "推定"]


def test_矢印の字は_label_を使い_無ければきっかけから括弧の補足を外す():
    s = st(["登録", "確定", "保留"], [{"from": "登録", "to": "確定", "trigger": "出荷の実績を受け取った（15 分ごと）", "when": "少ない（欠品・分けての出荷）"},
                                 {"from": "登録", "to": "保留", "trigger": "登録の時に確かめる", "when": "限度を超える", "label": "登録時の確認［与信の超過］"}])
    t = {(e["from"], e["to"]): e["text"] for e in model(s)["edges"]}
    assert t == {("登録", "確定"): "出荷の実績を受け取った［少ない］", ("登録", "保留"): "登録時の確認［与信の超過］"}


def test_長い字は切らずに全部を出し_欄を足すよう知らせる():
    """前の版はこの例で字を切っていなかったので、切る動きを確かめていなかった。1 枚では字が入らない例も足し、全文が出ることを見る。"""
    m = model(CASES["長い字"])
    assert whole_text(m, SF.sheets(m, W, H)) == []
    assert any(n["kind"] == "長い字" for n in m["notes"])
    s = big(6, 6, 3)      # 12 状態・18 遷移のどれも長い字
    s["transitions"] = [dict(t, trigger=LONG + str(i)) for i, t in enumerate(s["transitions"])]
    m = model(s)
    assert whole_text(m, SF.sheets(m, W, H)) == []


def test_1つの対象が2つの業務にあれば1つにまとめ_重複は1本():
    a = st(ORDER9, TRS9, main=MAIN9)
    b = st(["確定", "出荷指示済", "一部出荷", "出荷確定", "取り消し"], [t for t in TRS9 if t[0] in ("出荷指示済", "一部出荷") or (t[0] == "確定" and t[1] != "保留")])
    b["transitions"][0] = dict(b["transitions"][0], trigger=b["transitions"][0]["trigger"] + "（15 分ごと）")   # 括弧の補足だけの違いは同じ
    [m] = SF.subjects(doc(a, b))
    assert [p["id"] for p in m["processes"]] == ["BP-01", "BP-02"] and len(m["edges"]) == 16 and m["order"] == ORDER9
    assert not [n for n in m["notes"] if n["kind"] == "食い違い"]


def test_2つの業務で食い違う遷移は捨てずに知らせる():
    a = st(["確定", "出荷済", "保留"], [("確定", "出荷済", "実績を受け取った", "同じ数量"), ("確定", "保留", "止めた")], main=["確定", "出荷済"])
    b = st(["確定", "出荷済", "保留"], [("確定", "出荷済", "伝票を締めた", "同じ数量"), ("出荷済", "保留", "戻した")])
    [m] = SF.subjects(doc(a, b))
    assert sorted(e["text"] for e in m["edges"]) == ["伝票を締めた［同じ数量］", "実績を受け取った［同じ数量］", "戻した", "止めた"]
    ng = [n["text"] for n in m["notes"] if n["kind"] == "食い違い"]
    assert any("確定 → 出荷済" in x and "BP-01" in x and "BP-02" in x for x in ng)
    assert any("出荷済 → 保留" in x and "BP-02" in x for x in ng) and any("確定 → 保留" in x for x in ng)   # 片方にしか無い
    [sh] = SF.sheets(m, W, H)
    assert sum(ln["count"] for ln in sh["lines"]) == 4 and hits(sh) == []


def test_12状態18遷移までは1枚_超えたら全体の1枚と段階に分ける():
    s = CASES["12_18"]
    assert (len(s["order"]), len(s["transitions"])) == (12, 18)
    assert [x["kind"] for x in SF.sheets(model(s), W, H)] == ["whole"]
    m = model(CASES["27_48"])
    assert len(m["order"]) == 27 and len(m["edges"]) == 48
    shs = SF.sheets(m, W, H)
    assert shs[0]["kind"] == "overview" and len(shs) >= 3 and all(x["kind"] == "stage" for x in shs[1:])
    assert [b["state"] for b in shs[0]["boxes"]] == [x["name"] for x in shs[1:]]
    for x in shs[1:]:
        assert sum(b["role"] != "ghost" for b in x["boxes"]) <= SF.MAX_STATES and sum(ln["count"] for ln in x["lines"]) <= SF.MAX_EDGES
    said = "".join("".join(b["lines"]) for b in shs[0]["boxes"])
    assert all(o in said for o in m["order"])   # 全体の 1 枚を見れば、どの状態がどの段階かが分かる
    assert any(n["kind"] == "枚数" for n in m["notes"])


def test_形の崩れた原本でも止まらず_拾えない行を知らせる():
    m = model({"of": "受注", "order": ["登録"], "transitions": [{"from": "登録", "to": "確定", "trigger": "確かめた"}, {"to": "登録", "trigger": "受けた"},
                                                            {"from": "登録"}, "こわれた行"]})
    assert m["order"] == ["登録", "確定"] and [(e["from"], e["to"]) for e in m["edges"]] == [("登録", "確定"), (START, "登録")]
    assert any(n["kind"] == "読めない行" for n in m["notes"])
    assert SF.subjects({}) == [] and SF.subjects({"processes": [{"id": "BP-01", "name": "受注"}]}) == []
    m = model({"of": "受注", "order": ["登録", "確定"], "main_path": ["登録", "出荷"], "transitions": [{"from": "登録", "to": "確定", "trigger": "確かめた"}]})
    assert any("出荷" in n["text"] and n["kind"] == "普段の流れの誤り" for n in m["notes"])


# ---------------------------------------------------------------- 入り切らない材料（箱を広げる → 段階に分ける → 表の枚）
@pytest.mark.parametrize("loops,length", list(itertools.product(range(5), (4, 12, 21, 43))))
def test_境界の入力の組み合わせで_例外も抜けも重なりも切れた字も無い(loops, length):
    for fan in (0, 3, 8, 14):
        s = edge_case(loops, length, fan)
        m = model(s)
        shs = SF.sheets(m, W, H)
        body = [x for x in shs if x["kind"] != "overview"]
        drawn = [(ln["from"], ln["to"]) for x in body for ln in x["lines"] if ln["count"]] + [tuple(r[:2]) for x in body for r in x.get("rows", [])]
        assert sorted(drawn) == sorted((t["from"], t["to"]) for t in s["transitions"]), fan
        assert whole_text(m, shs) == [], fan
        assert [hits(x) + overlaps(x) + SF.problems(x) for x in shs] == [[]] * len(shs), fan
        if fan <= 3:       # 12 状態までで分岐が少なければ、箱を広げて 1 枚の図にする
            assert [x["kind"] for x in shs] == ["whole"], fan


def wide():
    """1 つの状態から 14 の状態へ分かれる対象（図には入り切らない）。"""
    return dict(edge_case(0, 4, 14), of="返品")


def test_図に入り切らない対象は表の枚にし_全文を載せる():
    m = model(wide())
    [sh] = SF.sheets(m, W, H)
    assert sh["kind"] == "table" and len(sh["rows"]) == 17 and sh["boxes"] == sh["lines"] == sh["labels"] == []
    assert ("確定", "完了", "終えた", "") in [tuple(r) for r in sh["rows"]]
    assert "（表）" in SF.heading(m, sh) and "表" in SF.lead(m, sh) and "図" not in SF.lead(m, sh)


def test_配置の途中で思わぬ誤りが出ても_その対象だけを表の枚にする(monkeypatch):
    monkeypatch.setattr(SF, "_layout", lambda *a: 1 / 0)
    m = model(dict(CASES["3つ"], of="思わぬ誤り"))
    [sh] = SF.sheets(m, W, H)
    assert sh["kind"] == "table" and len(sh["rows"]) == 4 and "ZeroDivisionError" in sh["error"]


def test_遷移の無い対象は箱だけの図にし_書くよう知らせる():
    m = model({"of": "見積", "order": ["作成中", "提出済", "失効"]})
    [sh] = SF.sheets(m, W, H)
    assert sh["kind"] == "whole" and [b["state"] for b in sh["boxes"]] == ["作成中", "提出済", "失効"]
    assert sh["lines"] == sh["marks"] == sh["labels"] == [] and hits(sh) == []
    assert any(n["kind"] == "遷移無し" and "transitions" in n["text"] for n in m["notes"])
    assert "まだ" in SF.lead(m, sh)
    assert SF.heading(m, sh) == "見積の状態"      # 流れが決まっていないので「〜から〜まで」と書かない
    many = model({"of": "見積", "order": [f"状態{i}" for i in range(20)]})
    got = SF.sheets(many, W, H)
    assert whole_text(many, got) == []


def test_対象の名前だけの記載も消えない():
    ms = SF.subjects(doc({"of": "見積"}, CASES["3つ"], {"of": "納品", "order": [], "transitions": []}))
    assert [m["of"] for m in ms] == ["見積", "受注", "納品"]
    assert all(SF.sheets(m, W, H) for m in ms) and any(n["kind"] == "遷移無し" for n in ms[0]["notes"])


def test_全体の枚の字も切らない():
    s = big(15, 3)
    s["transitions"] = [dict(t, trigger=f"{t['trigger']}ので次の担当の部署へ回した") for t in s["transitions"]]
    m = model(s)
    top = SF.sheets(m, W, H)[0]
    assert top["kind"] == "overview"
    texts_ = {flat(e["text"]) for e in m["edges"]}
    for t in top["labels"]:
        x = re.sub(r"ほか\d+本$", "", flat(t["lines"]))
        assert x in texts_ or re.fullmatch(r"移る矢印\d+本", x), x


def test_状態が少なくて分けたときは_多いのでと書かない():
    few, many = {"of": "受注", "order": ["a"] * 5, "edges": [], "main": ["a"], "finals": []}, model(CASES["27_48"])
    sh = {"kind": "overview", "main": ["a", "b"], "boxes": []}
    assert "多い" not in SF.lead(few, sh) and "段階に分けて" in SF.lead(few, sh) and "多い" in SF.lead(many, sh)


# ---------------------------------------------------------------- 知らせの中身
def test_同じ業務の中で同じ2状態の間に遷移が並ぶのは食い違いでない():
    m = model(st(["作成", "確定"], [("作成", "作成", "明細を直した"), ("作成", "作成", "端数を直した"), ("作成", "確定", "画面で確定した"), ("作成", "確定", "夜の処理で確定した")]))
    assert len(m["edges"]) == 4 and not [n for n in m["notes"] if n["kind"] == "食い違い"]
    # 短い字（label）が同じでも、きっかけの違う 2 行は 1 本にまとめない
    m = model({"of": "受注", "order": ["作成", "確定"], "transitions": [dict({"from": "作成", "to": "確定", "label": "確定した"}, trigger=t) for t in ("画面で確定した", "夜の処理で確定した")]})
    assert len(m["edges"]) == 2 and not [n for n in m["notes"] if n["kind"] == "食い違い"]
    both = doc(CASES["同じ所へ2本"], CASES["同じ所へ2本"])
    assert not [n for x in SF.subjects(both) for n in x["notes"] if n["kind"] == "食い違い"]


def _by(by, **kw):
    return {"of": "受注", "order": ["登録", "確定"], "transitions": [dict({"from": "登録", "to": "確定", "trigger": "確かめた", "when": "通る", "by": by}, **kw)]}


@pytest.mark.parametrize("a,b,has,no", [
    (_by("営業"), _by("経理"), ("誰が", "営業", "経理"), ("きっかけ", "条件")),
    (_by("営業"), _by("営業", trigger="承認した"), ("きっかけ", "確かめた", "承認した"), ("条件", "誰が")),
    (_by("営業"), _by("営業", when="同じ数量"), ("条件", "通る", "同じ数量"), ("きっかけ", "誰が"))])
def test_食い違いは_違う項目の名前と両方の値を書く(a, b, has, no):
    [m] = SF.subjects(doc(a, b))
    [n] = [n["text"] for n in m["notes"] if n["kind"] == "食い違い"]
    assert all(x in n for x in has + ("BP-01", "BP-02")) and not any(x in n for x in no), n


def test_片方の業務にだけ並ぶもう1本の遷移は_その字を書いて知らせる():
    a = _by("営業")
    b = _by("営業")
    b["transitions"].append({"from": "登録", "to": "確定", "trigger": "期限が来た"})
    [m] = SF.subjects(doc(a, b))
    [n] = [n["text"] for n in m["notes"] if n["kind"] == "食い違い"]
    assert "期限が来た" in n and "確かめた" not in n and len(m["edges"]) == 2


def test_後の業務にだけ短い字があれば使う():
    [m] = SF.subjects(doc(_by("営業"), _by("営業", label="確認済み")))
    assert [e["text"] for e in m["edges"]] == ["確認済み"] and not [n for n in m["notes"] if n["kind"] == "食い違い"]


def test_重なって走る線を見つける():
    [sh] = SF.sheets(model(CASES["3つ"]), W, H)
    assert SF.problems(sh) == []
    ln = max(sh["lines"], key=lambda x: abs(x["pts"][0][0] - x["pts"][-1][0]) + abs(x["pts"][0][1] - x["pts"][-1][1]))
    bad = dict(sh, lines=sh["lines"] + [dict(ln, id="別", to="別の先")])
    assert any("重なって走る" in x for x in SF.problems(bad))


def test_普段の流れの最後に先があれば_そのまま残ると書く():
    m = model(CASES["9つ_欄あり"])
    [sh] = SF.sheets(m, W, H)
    assert SF.stay(m, sh) == "脇道に進まない受注は、請求確定のまま残る。"
    m = model(CASES["普段の流れだけ12"])
    assert SF.stay(m, SF.sheets(m, W, H)[0]) == ""


def test_段階の枚には_どの段階から来るかを描く():
    shs = SF.sheets(model(CASES["27_48"]), W, H)[1:]
    said = [[flat(t["lines"]) for t in x["labels"] if re.fullmatch(r"段階\d+から", flat(t["lines"]))] for x in shs]
    assert said[0] == [] and all(len(x) == 1 for x in said[1:])
    assert said[1] == ["段階1から"]


# ---------------------------------------------------------------- 描いた物（スライド・HTML・検査・Excel）
def _case(tmp_path, br):
    p = tmp_path / "docs/01-requirements/02-business/business-requirements.yaml"
    p.parent.mkdir(parents=True)
    p.write_text(yaml.safe_dump(br, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return tmp_path


def _two():
    b = st(["出荷指示済", "出荷確定"], [TRS9[9]])
    return doc(st(ORDER9, TRS9, main=MAIN9), b, dict(CASES["3つ"], of="請求"))


def _deck(tmp_path, br, lead="業務の対象が、どの状態からどの状態へ移るかを示す。上の段が普段の流れ、下の段が脇道である。"):
    root = _case(tmp_path, br)
    prs = Presentation(str(rs.TEMPLATE))
    for sid in list(prs.slides._sldIdLst):      # 様式の型の見本の枚は外す（道具の render と同じ外し方）
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    d = rs.Deck(prs, "DOC-T", "試し")
    sec = {"type": "states", "source": "docs/01-requirements/02-business/business-requirements.yaml", "detail": "DOC-R01 第 3 部"}
    with rs.with_lead(d, lead):
        rs.r_states(d, root, sec)
    out = tmp_path / "x.pptx"
    prs.save(out)
    return Presentation(str(out)), out


def test_スライドは対象ごとに1枚で_PowerPoint_の図形で描く(tmp_path):
    prs, path = _deck(tmp_path, _two())
    assert [s.shapes.title.text for s in prs.slides] == ["受注の状態: 登録から請求確定まで", "請求の状態: 締め確定から発行確定まで"]
    s = prs.slides[0]
    names = [x.name for x in s.shapes]
    assert sorted(n[3:] for n in names if n.startswith("状態:")) == sorted(ORDER9)
    assert len([n for n in names if n.startswith("遷移:") and not n.endswith("→終わり")]) == 16
    assert not any(n.startswith(("判断", "条件")) for n in names)
    txt = "\n".join(x.text_frame.text for x in s.shapes if x.has_text_frame)
    assert "誰が" in txt and "システム要件定義書（Excel）の「状態」のシート" in txt.replace("\v", "") and "◇" not in txt and "遷移 16" not in txt
    assert "始まり" in txt and "終わり（この先へ移らない）" in txt and "普段の流れ" in txt and "脇道" in txt
    assert "BP-01" in txt and "BP-02" in txt   # 2 つの業務をまとめた
    assert [i for i in rs.check_pptx(path, toc=False)] == []


def test_スライドの箱と矢印は_layout_の座標のまま(tmp_path):
    prs, _ = _deck(tmp_path, _two())
    for s in prs.slides:
        bx = {x.name[3:]: x for x in s.shapes if x.name.startswith("状態:")}
        sizes = [r.font.size.pt for x in s.shapes if x.has_text_frame for p in x.text_frame.paragraphs for r in p.runs]
        assert min(sizes) >= 10
        for x in s.shapes:
            m = re.fullmatch(r"遷移:(.+)→(.+)", x.name)
            if not m or m[1] not in bx or m[2] not in bx:
                continue
            for b in (bx[m[1]], bx[m[2]]):   # 矢印の外枠が両方の箱に触れている
                assert x.left <= b.left + b.width + 9999 and x.left + x.width >= b.left - 9999
                assert x.top <= b.top + b.height + 9999 and x.top + x.height >= b.top - 9999


def test_スライドは27状態なら全体の1枚と段階ごとの枚(tmp_path):
    prs, path = _deck(tmp_path, doc(CASES["27_48"]))
    t = [s.shapes.title.text for s in prs.slides]
    assert t[0].startswith("受注の状態（全体）: ") and all(re.match(rf"受注の状態（段階 {i}）: ", x) for i, x in enumerate(t[1:], 1))
    assert rs.check_pptx(path, toc=False) == []


def test_HTML_も同じ形_対象ごとに1つの図():
    html = dg.render_figure("states", {"business-requirements": _two()}, doc_id="T")
    figs = re.findall(r"<figure.*?</figure>", html, re.S)
    assert len(figs) == 2
    svg = figs[0]
    assert svg.count('data-edge="') == 16 and svg.count('data-state="') == 9
    assert "担当:" not in svg and "ひし形" not in svg
    pos = [tuple(map(float, x)) for x in re.findall(r'data-state="[^"]+"[^>]*>\s*<rect x="([\d.]+)" y="([\d.]+)"', svg)]
    [sh] = [x for x in SF.sheets(SF.subjects(_two())[0], W, H)]
    first = min(pos)
    want = min((b["x"], b["y"]) for b in sh["boxes"])
    assert len(pos) == 9 and abs((max(p[0] for p in pos) - first[0]) / 96 - (max(b["x"] for b in sh["boxes"]) - want[0])) < 0.05


def _mixed():
    """描ける対象・入り切らない対象・遷移の無い対象・名前だけの対象が並ぶ原本。"""
    return doc(st(ORDER9, TRS9, main=MAIN9), wide(), {"of": "見積", "order": ["作成中", "提出済"]}, dict(edge_case(3, 21, 0), of="請求"), {"of": "納品"})


def test_入り切らない対象があっても_原本の対象が全部スライドに出る(tmp_path):
    br = _mixed()
    prs, path = _deck(tmp_path, br)
    t = [s.shapes.title.text for s in prs.slides]
    for bp in br["processes"]:
        assert any(x.startswith(f"{bp['states']['of']}の状態") for x in t), bp["states"]["of"]
    tables = [x.table for s in prs.slides for x in s.shapes if x.has_table and s.shapes.title.text.startswith("返品の状態（表）")]
    cells = [[c.text.replace("\v", "").replace("\n", "") for c in r.cells] for tb in tables for r in tb.rows]
    assert cells[0] == ["元の状態", "移る先", "きっかけ", "条件"] and len([c for c in cells if c != cells[0]]) == 17
    assert ["確定", "完了", "終えた", "—"] in cells
    said = "\n".join(x.text_frame.text for s in prs.slides for x in s.shapes if x.has_text_frame)
    assert "続きは表" not in said
    for of, want in (("見積", False), ("納品", False), ("受注", True)):      # 遷移が無い対象は、Excel の「状態」のシートに行が無いので案内しない
        [sl] = [s for s in prs.slides if s.shapes.title.text.startswith(f"{of}の状態")]
        assert ("「状態」のシート" in "".join(x.text_frame.text for x in sl.shapes if x.has_text_frame)) is want, of
    assert rs.check_pptx(path, toc=False) == []


def test_入り切らない対象があっても_原本の対象が全部_HTML_に出る():
    br = _mixed()
    html = dg.render_figure("states", {"business-requirements": br}, doc_id="T")
    assert "fig-missing" not in html and "失敗" not in html
    for bp in br["processes"]:
        assert f"{bp['states']['of']}の状態" in html
    [tb] = [x for x in re.findall(r"<table.*?</table>", html, re.S) if "返品の状態（表）" in x]
    assert tb.count("<tr") == 18 and "終えた" in tb
    assert html.count("<svg") >= 3


def test_HTML_の矢印に載せると_条件と_まとめた業務の全部の元の文が出る():
    a = _by("SH-01", trigger="登録の時に確かめる（自動）", when="通る（限度の中）", label="確認［通る］", inquiry=["INQ-012"])
    b = _by("SH-01", trigger="伝票を締めた", when="同じ数量", label="確認［通る］")
    svg = dg.render_figure("states", {"business-requirements": doc(a, b)}, doc_id="T")
    [tip] = {x for x in re.findall(r"<title>(.*?)</title>", svg, re.S) if x.startswith("登録 → 確定")}
    assert all(x in tip for x in ("登録の時に確かめる（自動）", "通る（限度の中）", "伝票を締めた", "同じ数量", "業務1", "業務2", "INQ-012"))      # 業務は読み手の名前で出る
    assert svg.count(f"<title>{tip}</title>") == 2      # 線の上でも、矢印の字の上でも出る


def _p3(tmp_path, br, gate=None):
    return [i for i in spec_check.run(tmp_path, gate, False).items if i["code"] == "P3"]


def test_検査は表にした対象と分けた対象と遷移の無い対象を_直し方を添えて低で知らせる(tmp_path):
    br = _mixed()
    br["processes"].append({"id": "BP-06", "name": "業務6", "states": dict(CASES["27_48"], of="契約")})
    br["processes"][3]["states"] = dict(edge_case(4, 43, 14), of="請求")
    _case(tmp_path, br)
    got = [i for i in _p3(tmp_path, br, "req")]
    assert {i["level"] for i in got} == {"info"}
    msg = {of: "\n".join(i["msg"] for i in got if i["msg"].startswith(of)) for of in ("受注", "返品", "見積", "請求", "契約", "納品")}
    assert "表の枚にした" in msg["返品"] and "15 の状態" in msg["返品"] and "分け" in msg["返品"]
    assert "表の枚にした" in msg["請求"] and "20 字以内" in msg["請求"] and "4 本" in msg["請求"]
    assert "transitions" in msg["見積"] and "transitions" in msg["納品"]
    n = len(SF.sheets(model(CASES["27_48"]), W, H)) - 1
    assert f"段階 {n} 枚" in msg["契約"]
    assert "表の枚" not in msg["受注"] and "段階" not in msg["受注"]


@pytest.mark.parametrize("break_,word", [
    (lambda sh: dict(sh, boxes=[dict(b, x=0.0, y=0.0) for b in sh["boxes"]]), "重なる"),
    (lambda sh: dict(sh, lines=sh["lines"][:-1] if sh["lines"][-1]["count"] else [x for x in sh["lines"] if not x["count"]]), "本と違う"),
    (lambda sh: dict(sh, kind="table", rows=[("a", "b", "c", "")] * 4, boxes=[], lines=[], labels=[], marks=[], error="ZeroDivisionError: x"), "ZeroDivisionError")])
def test_道具の誤りはエラーにし_原本の誤りでないと書く(tmp_path, monkeypatch, break_, word):
    _case(tmp_path, doc(CASES["3つ"]))
    real = SF.sheets
    monkeypatch.setattr(SF, "sheets", lambda *a: [break_(sh) for sh in real(*a)])
    err = [i["msg"] for i in _p3(tmp_path, None) if i["level"] == "error"]
    assert any(word in x and "道具の誤り" in x for x in err), err


def test_判断の検査の文に_図に無い形の名前を出さない(tmp_path):
    _case(tmp_path, doc({"of": "受注", "order": ["登録", "確定"], "transitions": [{"from": "登録", "to": "確定", "trigger": "確かめた", "decision": "通るか"}]}))
    got = [i["msg"] for i in spec_check.run(tmp_path, None, False).items if i["code"] == "P2"]
    assert got and not any("ひし形" in x for x in got)


def test_検査は推した事_食い違い_機能の空きを知らせ_止めない(tmp_path):
    br = doc({k: v for k, v in CASES["9つ_欄なし"].items()}, st(["出荷指示済", "出荷確定"], [("出荷指示済", "出荷確定", "伝票を締めた")]))
    _case(tmp_path, br)
    items = [i for i in spec_check.run(tmp_path, None, False).items if i["code"] == "P3"]
    msgs = "\n".join(i["msg"] for i in items)
    assert "普段の流れ" in msgs and "食い違" in msgs and "関わる機能" in msgs
    # 材料の空きは情報（低）で、ゲートでも止めない。業務どうしの食い違いは仕様の誤りなので警告（中）で、ゲートでは直すか残す理由を書くまで止める
    for gate, diff in ((None, "warn"), ("req", "error"), ("spec", "error")):
        got = [i for i in spec_check.run(tmp_path, gate, False).items if i["code"] == "P3"]
        assert {i["level"] for i in got if "（食い違い）" in i["msg"]} == {diff}, gate
        assert {i["level"] for i in got if "（食い違い）" not in i["msg"]} == {"info"}, gate


def test_業務どうしの食い違いは_残す理由を書けばゲートを通る(tmp_path):
    br = doc(CASES["9つ_欄なし"], st(["出荷指示済", "出荷確定"], [("出荷指示済", "出荷確定", "伝票を締めた")]))
    _case(tmp_path, br)
    p = tmp_path / "docs/00-project/check-waivers.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump({"waivers": [{"code": "P3", "where": "docs/01-requirements/02-business/business-requirements.yaml", "reason": "締めの日だけ別のきっかけで移る",
                                              "approved_by": "業務の担当", "until": "2099-12-31"}]}, allow_unicode=True), encoding="utf-8")
    got = [i for i in spec_check.run(tmp_path, "req", False).items if i["code"] == "P3" and "（食い違い）" in i["msg"]]
    assert got and {i["level"] for i in got} == {"warn"} and all("残す理由" in i["msg"] for i in got)


def test_Excel_の状態の行で_外した条件と誰がと機能を読める():
    br = _two()
    br["processes"][0]["states"]["transitions"][1].update(by="SH-02", fn=["FN-001"])
    rows = RM.state_rows(br, {"items": [{"id": "FN-001", "name": "受注確定", "kind": "機能"}]})
    r = next(x for x in rows if (x["from"], x["to"]) == ("登録", "確定"))
    assert (r["trigger"], r["when"], r["by"], r["fns"]) == ("登録時の確認", "通る", "SH-02", ["FN-001"])


def test_雛形と書き方の説明に_足した欄がある():
    root = pathlib.Path(SF.__file__).resolve().parents[1]
    assert "main_path" in (root / ".claude/skills/req-docs/references/schemas.md").read_text(encoding="utf-8")
    assert "main_path" in (root / "templates/blank/原本/docs/01-requirements/02-business/business-requirements.yaml").read_text(encoding="utf-8")


def test_図の材料の知らせは_フェーズゲートでも止めない():
    import check_levels as CL
    root = pathlib.Path(SF.__file__).resolve().parents[1]
    e = CL.load_table(root)["levels"]["P3"]
    assert e["level"] == "低" and e["from"] == "req" and e["what"] and e["why"]


# ---------------------------------------------------------------- 表の枚の残り（backlog 604 の④〜⑦）
def _one_per_state(monkeypatch):
    """1 枚の図にも、まとまった段階にも分けられない込み方を、段階の分け方を差し替えて作る。"""
    monkeypatch.setattr(SF, "_whole", lambda *a: None)
    monkeypatch.setattr(SF, "_stages", lambda m, cap: [[s] for s in m["order"]])


def test_分ける枚が状態の数に届くなら_表の枚にする(monkeypatch):
    _one_per_state(monkeypatch)
    m = model(st(ORDER9, TRS9, of="分かれる対象", main=MAIN9))
    shs = SF.sheets(m, W, H)
    assert [x["kind"] for x in shs] == ["table"], [x["kind"] for x in shs]
    [note] = SF.fit_notes(m, shs)
    assert note["kind"] == "表の枚" and "状態の数" in note["text"], note


def test_分ける枚が状態の数より少なければ_図のまま():
    m = model(big(10, 8))
    shs = SF.sheets(m, W, H)
    assert shs[0]["kind"] == "overview" and len(shs) < len(m["order"]), [x["kind"] for x in shs]


LONG_NO_PERIOD = "担当者が画面で数量とロット番号を確かめてから登録の釦を押し、" * 18      # 「。」の無い 500 字を超える文


def test_句点の無い長い升は_枚に入る高さの行に分け_文は_1_字も変えない():
    from pptx.util import Inches
    ws = [Inches(2), Inches(2), Inches(4), Inches(4)]
    avail = Inches(3.5)
    rows = rs.split_tall_row(["確定", "完了", LONG_NO_PERIOD, ""], ws, 10.5, avail)
    assert len(rows) > 1 and all(rs.row_height(r, ws, 10.5) <= avail for r in rows), [rs.row_height(r, ws, 10.5) / avail for r in rows]
    assert "".join(str(r[2]) for r in rows) == LONG_NO_PERIOD


def test_句点の無い長いきっかけの表の枚は_下へはみ出さない(tmp_path):
    bad = dict(wide(), of="長い返品")
    bad["transitions"][1]["trigger"] = LONG_NO_PERIOD
    prs, path = _deck(tmp_path, doc(bad))
    assert rs.check_pptx(path, toc=False) == []


NAMES_ONLY = [{"of": "見積"}, {"of": "納品"}]


def test_全部の対象が名前だけでも_対象の名前をスライドと_HTML_に出す(tmp_path):
    br = doc(*NAMES_ONLY)
    prs, path = _deck(tmp_path, br)
    said = "\n".join(x.text_frame.text for s in prs.slides for x in s.shapes if x.has_text_frame)
    html = dg.render_figure("states", {"business-requirements": br}, doc_id="T")
    for of in ("見積", "納品"):
        assert of in said and of in html, (of, said)


def test_遷移が無くて表の枚にした対象は_状態を並べたと知らせる():
    m = model({"of": "見積", "order": [f"状態{i}" for i in range(30)]})
    assert SF.sheets(m, W, H)[0]["kind"] == "table"
    [t] = [n["text"] for n in m["notes"] if n["kind"] == "遷移無し"]
    assert "状態だけを並べた" in t and "箱" not in t


def test_表の枚の表は_冒頭の文の下から始める(tmp_path):
    """節の冒頭の文（1 行）より、対象ごとに書き分ける冒頭の文（2 行）の方が高いときも、表は文の下から始める。"""
    prs, _ = _deck(tmp_path, doc(wide()), lead="状態。")
    slides = [s for s in prs.slides if any(x.has_table for x in s.shapes)]
    assert slides
    for s in slides:
        [table] = [x for x in s.shapes if x.has_table]
        [lead] = [x for x in s.shapes if x.name == "冒頭の文"]
        assert table.top >= lead.top + lead.height, (table.top, lead.top + lead.height)


def test_覚えた配置は写して返す(monkeypatch):
    m = model(wide())
    SF.sheets(m, W, H)[0]["rows"].clear()
    assert len(SF.sheets(m, W, H)[0]["rows"]) == 17


def test_覚える鍵に表の中身を入れる():
    """図の字（label）が同じでも、表に出る原本の文が違えば、別の対象の表を返さない。"""
    a, b = wide(), wide()
    for x, word in ((a, "返品の依頼を受けた"), (b, "返品の依頼を取り下げた")):
        x["transitions"][1].update(trigger=word, label="依頼")
    first, second = SF.sheets(model(a), W, H), SF.sheets(model(b), W, H)
    assert first[0]["rows"] != second[0]["rows"]
    assert any("取り下げた" in str(c) for r in second[0]["rows"] for c in r)


# ---------------------------------------------------------------- 段階の枚の、ほかの段階から入る遷移（backlog 604 の①）
def _own(shs):
    """段階の枚ごとの、自分の状態（破線の箱でないもの）。"""
    return [[b["state"] for b in x["boxes"] if b["role"] != "ghost"] for x in shs if x["kind"] == "stage"]


def _ghosts(sh):
    return {b["state"]: flat(b["lines"]) for b in sh["boxes"] if b["role"] == "ghost"}


def _from_word(sh):
    return [flat(t["lines"]) for t in sh["labels"] if re.fullmatch(r"段階[\d・]+から", flat(t["lines"]))]


def _twice_back():
    """段階 2 の最初の状態（契約済）へ、段階 1 と段階 3 の両方から移る対象。"""
    s = CASES["27_48"]
    return dict(s, transitions=s["transitions"] + [{"from": "保管済", "to": "契約済", "trigger": "やり直しになった"}])


def test_段階の枚には_ほかの段階から入る遷移を_元の状態の破線の箱から描く():
    m = model(CASES["段階をまたぐ"])
    shs = SF.sheets(m, W, H)
    assert [x["kind"] for x in shs] == ["overview", "stage", "stage"]
    second = shs[2]
    assert _ghosts(second) == {"取り消し": "取り消し（段階1）", "一部出荷": "一部出荷（段階1）"}
    said = {(ln["from"], ln["to"]): flat(next(t["lines"] for t in second["labels"] if t["id"] == ln["id"]))
            for ln in second["lines"] if ln["from"] in _ghosts(second)}
    assert said == {("取り消し", "返金済"): "前受け金を返した", ("一部出荷", "返品確定"): "返品を登録した"}
    assert ("ghost", "ほかの段階の状態") in SF.legend(m, second)
    assert hits(second) == [] and overlaps(second) == [] and SF.problems(second) == []
    # 段階 1 の枚は入ってくる元が無いので、破線の箱は行き先だけ
    assert set(_ghosts(shs[1])) == {"出荷確定", "返金済", "返品確定"}


@pytest.mark.parametrize("name", ["段階をまたぐ", "27_48", "27_欄なし", "2段階から戻る"])
def test_段階の枚に入る遷移は_抜けなく描かれ_本数は元の段階で1回だけ数える(name):
    m = model(_twice_back() if name == "2段階から戻る" else CASES[name])
    shs = SF.sheets(m, W, H)
    own = _own(shs)
    where = {s: k for k, g in enumerate(own) for s in g}
    total = 0
    for i, sh in enumerate(shs[1:]):
        led = bool(_from_word(sh))      # 左端の「段階 n から」は、普段の流れの最初の状態へ入る遷移を受け持つ
        want = {(e["from"], e["to"]) for e in m["edges"]
                if e["from"] != START and where[e["from"]] != i and where[e["to"]] == i and not (led and e["to"] == sh["main"][0])}
        total += len(want)
        assert want <= {(ln["from"], ln["to"]) for ln in sh["lines"]}, sh["name"]
        assert hits(sh) == [] and overlaps(sh) == [] and SF.problems(sh) == [], sh["name"]
    assert total
    assert sum(ln["count"] for x in shs[1:] for ln in x["lines"]) == len(m["edges"])


def test_左端の段階nからは_入ってくる段階を全部出す():
    shs = SF.sheets(model(_twice_back()), W, H)
    assert _from_word(shs[2]) == ["段階1・3から"]
    assert _from_word(shs[3]) == ["段階2から"]


def test_入る遷移を足しても_枚の数と段階の分け方は変わらない():
    assert [len(g) for g in _own(SF.sheets(model(CASES["27_48"]), W, H))] == [6, 7, 7, 7]
    assert [len(g) for g in _own(SF.sheets(model(_twice_back()), W, H))] == [6, 7, 7, 7]
    assert [sorted(g) for g in _own(SF.sheets(model(CASES["段階をまたぐ"]), W, H))] == [
        sorted(["登録", "保留", "確定", "出荷指示済", "一部出荷", "取り消し"]),
        sorted(["出荷確定", "検収済", "請求確定", "督促中", "入金済", "返品確定", "返金済"])]


def test_入る遷移が置けないときは_今の形のままにして_描いていないことを知らせる(monkeypatch):
    real = SF._layout

    def no_arrivals(g, w, h):
        if any(g["nodes"][e["from"]]["role"] == "ghost" for e in g["edges"]):
            return None
        return real(g, w, h)
    monkeypatch.setattr(SF, "_layout", no_arrivals)
    monkeypatch.setattr(SF, "_MEMO", {})
    m = model(CASES["段階をまたぐ"])
    shs = SF.sheets(m, W, H)
    assert [x["kind"] for x in shs] == ["overview", "stage", "stage"]
    assert _ghosts(shs[2]) == {} and sum(ln["count"] for x in shs[1:] for ln in x["lines"]) == len(m["edges"])
    [note] = SF.fit_notes(m, shs)
    assert "取り消し → 返金済" in note["text"] and "一部出荷 → 返品確定" in note["text"] and "段階 2" in note["text"]


def test_HTML_の段階の図にも_ほかの段階から入る遷移を描く():
    html = dg.render_figure("states", {"business-requirements": doc(CASES["段階をまたぐ"])}, doc_id="T")
    second = re.findall(r"<figure.*?</figure>", html, re.S)[2]
    assert second.count("（段階 1）") == 2
    assert "<title>取り消し → 返金済: 前受け金を返した</title>" in second and "<title>一部出荷 → 返品確定: 返品を登録した</title>" in second
    assert "ほかの段階の状態" in second


def test_検査は段階をまたぐ対象を_道具の誤りにしない(tmp_path):
    _case(tmp_path, doc(CASES["段階をまたぐ"]))
    assert [i["msg"] for i in _p3(tmp_path, None) if i["level"] == "error"] == []


# ---------------------------------------------------------------- 注が指す Excel（backlog 604 の②）
NOW = "誰が・詳しい条件・関わる機能は、システム要件定義書（Excel）の「状態」のシート"
BEFORE = "誰が・詳しい条件・関わる機能は、機能要件をまとめた後に作るシステム要件定義書（Excel）の「状態」のシート"
FR_REL = "docs/01-requirements/03-system/functional-requirements.yaml"
R01 = pathlib.Path(SF.__file__).resolve().parents[1] / "templates/slides/r01.yaml"


def _states_section():
    return next(s for s in yaml.safe_load(R01.read_text(encoding="utf-8"))["slides"] if s["type"] == "states")


def _write_fr(root, items):
    p = root / FR_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump({"items": items}, allow_unicode=True), encoding="utf-8")


def _noted(tmp_path, items, **over):
    """案件の r01.yaml の状態の節（over で上書き）でスライドを作り、枚の字を返す。items: 機能要件（None はファイル無し）。"""
    root = _case(tmp_path, doc(CASES["9つ_欄あり"]))
    if items is not None:
        _write_fr(root, items)
    prs = Presentation(str(rs.TEMPLATE))
    for sid in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    d = rs.Deck(prs, "DOC-T", "試し")
    rs.r_states(d, root, dict(_states_section(), **over))
    return "\n".join(x.text_frame.text for s in prs.slides for x in s.shapes if x.has_text_frame).replace("\v", "").replace("\n", "")


FN = [{"id": "FN-001", "name": "受注確定", "kind": "機能"}]


@pytest.mark.parametrize("items", [None, []])
def test_機能要件が_1_件も無い段の注は_後で作る_Excel_と書く(tmp_path, items):
    said = _noted(tmp_path, items)      # 雛形の r01.yaml は note を持つ。書き替えていなければ道具が切り替える
    assert BEFORE in said and NOW not in said


def test_機能要件がある段の注は_今の文のまま(tmp_path):
    said = _noted(tmp_path, FN)
    assert NOW in said and "後に作る" not in said


def test_案件が書き替えた注は_機能要件が無くても上書きしない(tmp_path):
    said = _noted(tmp_path, None, note="詳しい条件は別紙の条件の一覧")
    assert "詳しい条件は別紙の条件の一覧" in said and "システム要件定義書" not in said


@pytest.mark.parametrize("data,want", [({}, BEFORE), ({"functional-requirements": {"items": []}}, BEFORE),
                                       ({"functional-requirements": {"items": FN}}, NOW)])
def test_HTML_の注も_機能要件の有無で切り替える(data, want):
    html = dg.render_figure("states", dict(data, **{"business-requirements": doc(CASES["9つ_欄あり"])}), doc_id="T")
    assert want + "。" in html and (BEFORE if want == NOW else NOW) not in html


@pytest.mark.parametrize("start", [None, []])
def test_機能要件を足したら_前の注のスライドは作り直しになる(tmp_path, start):
    root = _case(tmp_path, doc(CASES["9つ_欄あり"]))
    if start is not None:
        _write_fr(root, start)
    m = yaml.safe_load(R01.read_text(encoding="utf-8"))
    mapping = tmp_path / "states.yaml"
    mapping.write_text(yaml.safe_dump(dict(m, slides=[_states_section()], checklists=[]), allow_unicode=True, sort_keys=False), encoding="utf-8")
    out = tmp_path / "out/states.pptx"
    tpl = rs.build_template(tmp_path / "t.pptx")
    rs.build(root, out, mapping, template=tpl)
    assert not [r for r in rs.stale_reasons(root, out, mapping, template=tpl) if "原本" in r]
    _write_fr(root, FN)
    assert [r for r in rs.stale_reasons(root, out, mapping, template=tpl) if FR_REL in r]


def test_スライドの_ほかの段階から入る矢印も_遷移の名前の図形にする(tmp_path):
    prs, path = _deck(tmp_path, doc(CASES["段階をまたぐ"]))
    names = [x.name for x in list(prs.slides)[2].shapes]
    assert "遷移:取り消し→返金済" in names and "遷移:一部出荷→返品確定" in names
    assert not [n for n in names if n.startswith("入口→") and n != "入口→出荷確定"]   # 「入口」は左端の「段階 n から」の矢印だけ
    assert rs.check_pptx(path, toc=False) == []


# ---------------------------------------------------------------- 置けなかった入る遷移を、紙の上でも分かるようにする
def _random(seed, extra=22):
    """遷移の多い無作為の対象（置けない遷移が出る）。"""
    r = random.Random(seed)
    n = r.randint(13, 24)
    nm = r.randint(5, min(12, n - 3))
    names = [f"状態{i:02d}" for i in range(n)]
    main, side = names[:nm], names[nm:]
    es = [(START, main[0])] + list(zip(main, main[1:])) + [(r.choice(main), x) for x in side]
    es += [(r.choice(names), r.choice(names)) for _ in range(r.randint(1, extra))]
    words = ["確認した", "承認した", "差し戻して直した内容を登録した", "取り消した", "締めで請求書に載せた"]
    trs = [({"to": b, "trigger": r.choice(words)} if a == START else {"from": a, "to": b, "trigger": r.choice(words)})
           for a, b in dict.fromkeys((a, b) for a, b in es if a != b)]
    return {"of": "対象", "order": names, "main_path": main, "transitions": trs}


def _incoming(m, shs):
    """段階の枚ごとの (枚, ほかの段階から入る遷移の組, 段階の番号の引き)。"""
    own = _own(shs)
    where = {s: k for k, g in enumerate(own) for s in g}
    return [(sh, [(e["from"], e["to"]) for e in m["edges"] if e["from"] != START and where[e["from"]] != i and where[e["to"]] == i], where)
            for i, sh in enumerate(shs[1:])]


def _label_stages(sh):
    return [int(x) for w in _from_word(sh) for x in re.findall(r"\d+", w)]


def _accounted(sh, into, where, note):
    """入る遷移の全部が、図の矢印・左端の字・注に書いた名前・注の「N 本」のどれかに、ちょうど 1 回ある。"""
    drawn = [(ln["from"], ln["to"]) for ln in sh["lines"] if ln.get("arrival")]
    first = sh["main"][0]
    led = [(a, b) for a, b in into if b == first and where[a] + 1 in _label_stages(sh) and (a, b) not in drawn]
    named = [(a, b) for a, k, b in re.findall(r"(状態\d\d|[^、:（）\s]+)（段階 (\d+)）→ ([^、（）]+)", note)]
    rest = re.search(r"(?:ほか|遷移) (\d+) 本は", note)
    assert not set(named) & (set(drawn) | set(led))
    assert len(drawn) + len(led) + len(named) + (int(rest.group(1)) if rest else 0) == len(into), (sh["name"], note, into)
    assert set(drawn) | set(named) <= set(into)


@pytest.mark.parametrize("seed", [6, 9])
def test_置けない遷移がある対象でも_描いた物と注に書いた物を合わせると_入る遷移の全部になる(seed):
    m = model(_random(seed))
    shs = SF.sheets(m, W, H)
    missed = 0
    for sh, into, where in _incoming(m, shs):
        note = SF.missed_note(sh, True)
        assert bool(note) == bool(sh["missed"])
        _accounted(sh, into, where, note)
        missed += len(sh["missed"])
        assert all(where[a] + 1 in _label_stages(sh) for a, *_ in sh["missed"]) or not _label_stages(sh), sh["name"]      # 置けなかった物の段階も左端に書く
        assert LB.zen(note) <= SF.MISSED_LINE
        assert hits(sh) == [] and overlaps(sh) == [] and SF.problems(sh) == [], sh["name"]
    assert missed


def _refuse(monkeypatch, bad):
    """bad(元の状態, 移る先) の入る矢印は置けないことにする。"""
    real = SF._layout

    def layout(g, w, h):
        if any(g["nodes"][e["from"]]["role"] == "ghost" and bad(e["from"], e["to"]) for e in g["edges"]):
            return None
        return real(g, w, h)
    monkeypatch.setattr(SF, "_layout", layout)
    monkeypatch.setattr(SF, "_MEMO", {})


def test_全部が置けなければ_置ける分だけは描き_残りを注に書く(monkeypatch):
    _refuse(monkeypatch, lambda a, b: a == "取り消し")
    m = model(CASES["段階をまたぐ"])
    second = SF.sheets(m, W, H)[2]
    assert list(_ghosts(second)) == ["一部出荷"]
    assert [x[:2] for x in second["missed"]] == [("取り消し", "返金済")]
    assert SF.missed_note(second, True) == "この枚に描いていない遷移: 取り消し（段階 1）→ 返金済（前受け金を返した）"


def test_置けなかった遷移の元の段階も_左端の字に書く(monkeypatch):
    _refuse(monkeypatch, lambda a, b: True)
    shs = SF.sheets(model(_twice_back()), W, H)
    assert _from_word(shs[2]) == ["段階1・3から"]
    second = SF.sheets(model(CASES["27_48"]), W, H)
    for sh, into, where in _incoming(model(CASES["27_48"]), second):
        if sh["missed"] and _label_stages(sh):
            assert {where[a] + 1 for a, _ in [x[:2] for x in sh["missed"]]} <= set(_label_stages(sh))


def test_注が1行に入らなければ_ほか何本と_Excel_を指す():
    sh = {"missed": [(f"状態{i:02d}", "確認中", 1, "直した") for i in range(6)]}
    note = SF.missed_note(sh, True)
    assert note.startswith("この枚に描いていない遷移: 状態00（段階 1）→ 確認中（直した）、")
    assert note.endswith("本は、システム要件定義書（Excel）の「状態」のシートにある") and "ほか " in note and LB.zen(note) <= SF.MISSED_LINE
    assert SF.missed_note(sh, False).endswith("本は、機能要件をまとめた後に作るシステム要件定義書（Excel）の「状態」のシートにある")
    assert SF.missed_note({"missed": []}, True) == SF.missed_note({}, True) == ""
    long = {"missed": [("と" * 60, "に" * 30, 2, "")]}
    assert SF.missed_note(long, True) == "この枚に描いていない遷移 1 本は、システム要件定義書（Excel）の「状態」のシートにある"


@pytest.mark.parametrize("items,book", [(None, "機能要件をまとめた後に作るシステム要件定義書"), (FN, "システム要件定義書")])
def test_スライドと_HTML_は_置けなかった物がある枚の注にだけ書き足す(tmp_path, monkeypatch, items, book):
    plain, _ = _deck(tmp_path / "plain", doc(CASES["段階をまたぐ"]))
    before = [[x.text_frame.text for x in s.shapes if x.name == "詳細と注記"] for s in plain.slides]
    assert "描いていない" not in str(before)
    _refuse(monkeypatch, lambda a, b: True)
    root = _case(tmp_path / "x", doc(CASES["段階をまたぐ"]))
    if items:
        _write_fr(root, items)
    d = rs.Deck(Presentation(str(rs.TEMPLATE)), "DOC-T", "試し")
    rs.r_states(d, root, _states_section())
    said = ["".join(x.text_frame.text for x in s.shapes if x.name == "詳細と注記").replace("\v", "").replace("\n", "") for s in d.prs.slides]
    said = said[-3:]
    assert "描いていない" not in said[0] + said[1]
    assert "この枚に描いていない遷移: " in said[2] and "取り消し（段階 1）→ 返金済" in said[2]
    data = {"business-requirements": doc(CASES["段階をまたぐ"]), **({"functional-requirements": {"items": items}} if items else {})}
    figs = re.findall(r"<figure.*?</figure>", dg.render_figure("states", data, doc_id="T"), re.S)
    assert "描いていない" not in figs[0] + figs[1] and "この図に描いていない遷移: " in figs[2]


def test_破線の箱の段階の行は_途中で折らない():
    for m in (model(_random(9)), model(CASES["段階をまたぐ"])):
        for sh in SF.sheets(m, W, H):
            for b in sh["boxes"]:
                if b["role"] == "ghost":
                    assert re.fullmatch(r"（段階 \d+）", b["lines"][-1]), b["lines"]


def test_箱の字の行が箱の高さを超える所を見つける():
    box = {"state": "受付", "role": "ghost", "x": 1, "y": 1, "w": 0.7, "h": 0.5, "lines": ["受付", "（段階", "1）"], "pt": 10.5}
    sh = {"boxes": [box], "lines": [], "labels": [], "marks": [], "w": 12, "h": 4}
    assert SF.problems(sh) == ["箱「受付」の字が箱の高さを超える"]
    assert SF.problems(dict(sh, boxes=[dict(box, h=0.7)])) == []


def test_脇道の箱が無くても_入る矢印だけの枚の凡例に_戻る_別の道を出す():
    m = model(CASES["段階をまたぐ"])
    sh = {"kind": "stage", "boxes": [{"state": "確定", "role": "main"}, {"state": "取り消し", "role": "ghost"}], "marks": [],
          "lines": [{"from": "取り消し", "to": "確定", "main": False, "count": False, "arrival": True}]}
    assert ("side", "戻る・別の道") in SF.legend(m, sh)


def test_HTML_の読み上げの遷移の本数は_入る矢印も数える():
    html = dg.render_figure("states", {"business-requirements": doc(CASES["段階をまたぐ"])}, doc_id="T")
    second = re.findall(r"<figure.*?</figure>", html, re.S)[2]
    sh = SF.sheets(model(CASES["段階をまたぐ"]), W, H)[2]
    n = sum(bool(ln["count"] or ln.get("arrival")) for ln in sh["lines"])
    assert n > sum(ln["count"] for ln in sh["lines"]) and f"。遷移は {n} 本。" in second


def test_長い升が_2_列あっても_枚に入る高さの行に分ける():
    """一番高い 1 列だけを分けると、もう 1 列の長い升が下へはみ出す（backlog 604）。"""
    from pptx.util import Inches
    ws = [Inches(2), Inches(2), Inches(4), Inches(4)]
    avail = Inches(3.5)
    other = "担当者が理由を書いて、責任者が画面で内容を確かめてから差し戻す。" * 14
    rows = rs.split_tall_row(["確定", "完了", LONG_NO_PERIOD, other], ws, 10.5, avail)
    assert len(rows) > 1 and all(rs.row_height(r, ws, 10.5) <= avail for r in rows), [rs.row_height(r, ws, 10.5) / avail for r in rows]
    assert "".join(str(r[2]) for r in rows) == LONG_NO_PERIOD and "".join(str(r[3]) for r in rows) == other
    assert [r[1] for r in rows] == ["完了"] * len(rows) and rows[0][0] == "確定"


@pytest.mark.parametrize("short, table", [(1, True), (2, False)], ids=["枚の数が状態の数に届く", "1 枚少ない"])
def test_段階の枚と全体の_1_枚の数が_状態の数に届くところが境目(monkeypatch, short, table):
    """段階の数が「状態の数 - 1」なら、全体の 1 枚を足した枚の数が状態の数になる。そこから表の枚にする。"""
    m = model(st(ORDER9, TRS9, of="境目の対象", main=MAIN9))
    k = len(m["order"]) - short
    groups = [[s] for s in m["order"][:k - 1]] + [m["order"][k - 1:]]
    monkeypatch.setattr(SF, "_whole", lambda *a: None)
    monkeypatch.setattr(SF, "_stages", lambda m_, cap: groups)
    monkeypatch.setattr(SF, "_stage", lambda *a: {})
    monkeypatch.setattr(SF, "_overview", lambda *a: {"boxes": []})
    got = SF._figure(m, W, H)
    assert (got is None) is table, (k, got and len(got))


def test_句点も読点も無い長い升は_行の切れ目で分ける():
    from pptx.util import Inches
    ws = [Inches(2), Inches(2), Inches(4), Inches(4)]
    avail = Inches(3.5)
    text = LONG_NO_PERIOD.replace("、", "")
    rows = rs.split_tall_row(["確定", "完了", text, ""], ws, 10.5, avail)
    assert len(rows) > 1 and all(rs.row_height(r, ws, 10.5) <= avail for r in rows), [rs.row_height(r, ws, 10.5) / avail for r in rows]
    assert "".join(str(r[2]) for r in rows) == text
