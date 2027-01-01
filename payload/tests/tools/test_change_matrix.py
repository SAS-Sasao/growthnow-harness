"""追加開発の検査の総当たり: 変更 1 件の状態 × 操作 × 見る場所。

土台の決まり: main に入った台帳と中身のファイルが正。承認か却下の記録が main に入った件は動かない。直したいときは新しい番号で変更を起こす。
期待は下の表に人が書いた物で、道具の出力から写さない。升は「止 記号」（エラー）・「知 記号」（知らせるだけ）・「—」（何も出ない）。
通常 = 変更の確認依頼ごとの spec_check、凍結 = spec_check --release spec、壁 = 承認の欄が変わる依頼を止める change_log.py guard。
"""
import shutil

import change_record as REC
import pytest
import spec_check
from anchor_case import FR, freeze
from change_case import BODY, CR, LEDGER, NEW, OLD, ROW, approved, case, commit, dump, file_of, fixed, read, reflect, reviewed, set_row, sign

P2 = "同じ注文を 2 件にしない。"
P2_NEW = "同じ注文を 2 件にしない。電話の注文は受付番号で見分ける。"
MATRIX = """
| 状態 | 操作 | 通常 | 凍結 | 壁 |
|---|---|---|---|---|
| 起票 | 何もしない | — | — | — |
| 起票 | 中身を変える | — | — | — |
| 起票 | 費用を変える | — | — | — |
| 起票 | 承認の人を変える | — | — | 止 |
| 起票 | 消す | 知 CH13 | 知 CH13 | — |
| 起票 | 原本を先に変える | 止 CH11 | 止 CH11 | — |
| 起票 | 原則を変える | 止 CH11 | 止 CH11 | — |
| 受託側だけ承認 | 何もしない | — | — | — |
| 受託側だけ承認 | 中身を変える | 止 CH13 | 止 CH13 | 止 |
| 受託側だけ承認 | 費用を変える | 止 CH13 | 止 CH13 | 止 |
| 受託側だけ承認 | 承認の人を変える | 止 CH13 | 止 CH13 | 止 |
| 受託側だけ承認 | 消す | 止 CH13 | 止 CH13 | 止 |
| 受託側だけ承認 | 原本を先に変える | 止 CH11 | 止 CH11 | — |
| 受託側だけ承認 | 原則を変える | 止 CH11 | 止 CH11 | — |
| 双方承認 | 何もしない | — | 止 CH12 | — |
| 双方承認 | 中身を変える | 止 CH13 | 止 CH12 CH13 | 止 |
| 双方承認 | 費用を変える | 止 CH13 | 止 CH12 CH13 | 止 |
| 双方承認 | 承認の人を変える | 止 CH13 | 止 CH12 CH13 | 止 |
| 双方承認 | 消す | 止 CH13 | 止 CH12 CH13 | 止 |
| 双方承認 | 原本を先に変える | — | 止 CH12 | — |
| 双方承認 | 原則を変える | — | 止 CH12 | — |
| 反映済み | 何もしない | — | — | — |
| 反映済み | 中身を変える | 止 CH13 | 止 CH13 | 止 |
| 反映済み | 費用を変える | 止 CH13 | 止 CH13 | 止 |
| 反映済み | 承認の人を変える | 止 CH13 | 止 CH13 | 止 |
| 反映済み | 消す | 止 CH13 | 止 CH13 | 止 |
| 反映済み | 原本を先に変える | 止 CH12 | 止 CH12 | — |
| 反映済み | 原則を変える | 止 CH12 | 止 CH12 | — |
| 却下 | 何もしない | — | — | — |
| 却下 | 中身を変える | 止 CH13 | 止 CH13 | 止 |
| 却下 | 費用を変える | 止 CH13 | 止 CH13 | 止 |
| 却下 | 承認の人を変える | 止 CH13 | 止 CH13 | 止 |
| 却下 | 消す | 止 CH13 | 止 CH13 | 止 |
| 却下 | 原本を先に変える | 止 CH11 | 止 CH11 | — |
| 却下 | 原則を変える | 止 CH11 | 止 CH11 | — |
| 取り下げ | 何もしない | — | — | — |
| 取り下げ | 中身を変える | 止 CH13 | 止 CH13 | 止 |
| 取り下げ | 費用を変える | 止 CH13 | 止 CH13 | 止 |
| 取り下げ | 承認の人を変える | 止 CH13 | 止 CH13 | 止 |
| 取り下げ | 消す | 止 CH13 | 止 CH13 | 止 |
| 取り下げ | 原本を先に変える | 止 CH11 | 止 CH11 | — |
| 取り下げ | 原則を変える | 止 CH11 | 止 CH11 | — |
| 前の形の記録 | 何もしない | — | — | — |
| 前の形の記録 | 中身を変える | 知 CH13 | 知 CH13 | — |
| 前の形の記録 | 費用を変える | 知 CH13 | 知 CH13 | — |
| 前の形の記録 | 承認の人を変える | 知 CH13 | 知 CH13 | 止 |
| 前の形の記録 | 消す | 知 CH13 | 知 CH13 | 止 |
| 前の形の記録 | 原本を先に変える | — | — | — |
| 前の形の記録 | 原則を変える | — | — | — |
"""
CELLS = [[c.strip() for c in line.strip("| ").split("|")] for line in MATRIX.strip().splitlines()[2:]]
STATES = list(dict.fromkeys(c[0] for c in CELLS))
ACTS = list(dict.fromkeys(c[1] for c in CELLS))
TWO = {"changes": [BODY["changes"][1], {"at": "FN-001", "field": "principles", "before": P2, "after": P2_NEW}],
       "principles": [{"at": "FN-001", "number": 2, "effect": "変える", "how": "見分け方を足す"}]}
HAND = {"decision": "承認", "decided_by": "発注元の PM", "decided_on": "2027-01-09", "approved_vendor_by": "開発側の PM",
        "approved_vendor_on": "2027-01-08", "approved_client_by": "発注元の PM", "approved_client_on": "2027-01-09"}


def make(root, state):
    """状態を、正しい道だけで作って main に入れる。"""
    if state == "前の形の記録":
        return case(root, row=HAND, file=False, main=True)
    root = case(root, body=TWO, main=True)
    if state == "受託側だけ承認":
        sign(root)
    elif state == "却下":
        sign(root, "発注元", "発注元の PM", "2027-01-09", verdict="却下")
    elif state != "起票":
        approved(root)
    if state == "反映済み":
        reflect(root)
        reviewed(root)
        freeze(root, "spec/v2")
        commit(root, main=True)
        fixed(root)
    if state == "取り下げ":
        doc = read(root, LEDGER)
        doc["items"].append({**ROW, "id": "CR-002", "title": "名前を残す変更をやめる", "kind": "削除"})
        dump(root, LEDGER, doc)
        dump(root, file_of("CR-002"), {"id": "CR-002", "base": "spec/v1", "withdraws": ["CR-001"]})
        commit(root, main=True)
        approved(root, cid="CR-002")
    commit(root, state, main=True)
    return root


def act(root, state, what):
    """枝でする操作。中身・費用・人を変えるときは、指紋も一緒に計算し直す（ごまかすつもりの書き換えまで見る）。"""
    old = state == "前の形の記録"
    if what == "中身を変える":
        if old:
            set_row(root, content="依頼の内容を書き換えた")
        else:
            doc = read(root, CR)
            doc["changes"][0]["after"] += "。メーカー名も残す"
            dump(root, CR, doc)
    elif what == "費用を変える":
        set_row(root, impact={"cost_effect": "有", "cost_amount": 5000000})
    elif what == "承認の人を変える":
        side = {"却下": {"rejected_by": "別の人"}, "受託側だけ承認": {"approved_vendor_by": "別の人"}, "起票": {k: v for k, v in HAND.items() if k.startswith("approved")}}
        set_row(root, **side.get(state, {"approved_client_by": "別の人", "approved_client_on": "2027-01-10"}))
    elif what == "消す":
        doc = read(root, LEDGER)
        doc["items"] = [r for r in doc["items"] if r["id"] != "CR-001"]
        dump(root, LEDGER, doc)
        (root / CR).unlink(missing_ok=True)
    elif what in ("原本を先に変える", "原則を変える"):
        field = "rules" if what == "原本を先に変える" else "principles"
        was, now = {"rules": (OLD, NEW), "principles": (P2, P2_NEW)}[field]
        if state == "反映済み":      # もう入っているので、承認なしで前の文へ戻す
            was, now = now, was
        doc = read(root, FR)
        row = next(r for r in doc["items"] if r["id"] == "FN-001")
        row[field] = [({**x, "text": now} if isinstance(x, dict) else now) if (x["text"] if isinstance(x, dict) else x) == was else x for x in row[field]]
        assert now in str(row[field])
        dump(root, FR, doc)
    if what in ("中身を変える", "費用を変える", "承認の人を変える") and not old and (state != "起票" or what == "承認の人を変える"):
        row = next(r for r in read(root, LEDGER)["items"] if r["id"] == "CR-001")
        set_row(root, approved_file=REC.fingerprint(read(root, CR), row), approved_commit="0000000")


def told(root, release):
    items = [i for i in spec_check.run(root, release, False).items if i["code"].startswith("CH") and i["code"] != "CH5"]   # CH5 は、起票から日がたつと出る
    stop, note = (sorted({i["code"] for i in items if (i["level"] == "error") is e}, key=lambda c: int(c[2:])) for e in (True, False))
    return " ／ ".join(x for x in ("止 " + " ".join(stop) if stop else "", "知 " + " ".join(note) if note else "") if x) or "—"


@pytest.fixture(scope="module")
def states(tmp_path_factory):
    made = {}

    def get(state):
        if state not in made:
            made[state] = make(tmp_path_factory.mktemp("s") / "p", state)
        return made[state]
    return get


def test_表は_7_つの状態と_6_つの操作と何もしない場合を全部持つ():
    assert len(STATES) == 7 and len(ACTS) == 7 and len(CELLS) == 49 == len({(c[0], c[1]) for c in CELLS})


@pytest.mark.parametrize("state, what, normal, frozen, wall", CELLS, ids=[f"{c[0]}-{c[1]}" for c in CELLS])
def test_総当たり(states, tmp_path, state, what, normal, frozen, wall):
    root = tmp_path / "p"
    shutil.copytree(states(state), root, symlinks=True)
    act(root, state, what)
    assert (told(root, None), told(root, "spec")) == (normal, frozen)
    assert bool(REC.guard(root, "origin/main", "feat/x", "someone")) == (wall == "止")


# ---- 正しい順の 3 件（追加・変更・取り下げ）は、起票から次の作業まで 1 件も鳴らない
RIGHT = {
    "追加": {"changes": [{"at": "FN-005", "field": "rules", "after": "受注が確定した時点の商品名を受注に残す"}], "principles": [], "master_values": []},
    "変更": {**TWO, "master_values": []},
    "取り下げ": {"changes": [{"at": "FN-001", "field": "rules", "before": OLD}], "principles": [], "master_values": []},
}


@pytest.mark.parametrize("kind", RIGHT)
def test_正しい順なら_最後まで何も鳴らない(tmp_path, kind):
    root = case(tmp_path, body=RIGHT[kind])
    quiet = lambda *freezes: [told(root, r) for r in (None, *freezes)]   # noqa: E731
    assert quiet("spec") == ["—", "—"]
    commit(root, "起票", main=True)
    sign(root)
    assert quiet() == ["—"]
    commit(root, "受託側", main=True)
    sign(root, "発注元", "発注元の PM", "2027-01-09", actor="client-login")
    assert quiet() == ["—"]
    commit(root, "発注元", main=True)
    assert quiet() == ["—"]
    reflect(root)
    assert quiet() == ["—"]
    reviewed(root)
    assert quiet("spec") == ["—", "—"]
    commit(root, "反映", main=True)
    freeze(root, "spec/v2")
    fixed(root)
    assert quiet("spec") == ["—", "—"]
    commit(root, "反映した版", main=True)
    set_row(root, contract_signed_on="2027-02-01", impact={"effort_days": 9})   # 後から分かる物と、社内の数は直せる
    assert quiet("spec") == ["—", "—"]


def test_承認を取り直す道は_新しい番号で起こすこと(tmp_path):
    """承認した後に中身を直したくなった: 新しい番号で起こし、前の件をやめると書いて承認を受ける。"""
    root = make(tmp_path, "双方承認")
    doc = read(root, LEDGER)
    doc["items"].append({**ROW, "id": "CR-002", "title": "直した中身"})
    dump(root, LEDGER, doc)
    body = read(root, CR)
    body["changes"][0]["after"] += "。メーカー名も残す"
    dump(root, file_of("CR-002"), {**body, "id": "CR-002", "withdraws": ["CR-001"]})
    commit(root, main=True)
    approved(root, cid="CR-002")
    assert told(root, "spec") == "止 CH12"      # 新しい件が、まだ入っていない
    reflect(root, cid="CR-002")
    reviewed(root, "CR-002")
    assert (told(root, None), told(root, "spec")) == ("—", "—")
