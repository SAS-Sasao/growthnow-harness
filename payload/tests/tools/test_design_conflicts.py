"""同じ機能を受け持つ設計の原本どうしの食い違い（D22。tools/design_conflicts.py）。

試しの案件で設計チームを初回で回した独立レビュー（2026-12-21）の H2。重い指摘 R2-03（EDI の取り込みのトランザクションの単位と、
行を取れないときの扱いが、機能・バッチ・結合テストで違う）と R2-04（「待つ」と書いた段が行を取らない）を、機械で出す。
"""
import design_conflicts as DC
from conftest import graded
import spec_check
from test_design_trace import _ready
from test_render import make

ARCH = {"data_protection": [
    {"id": "DP-02", "topic": "トランザクションの境界", "decision": "ジョブは処理の単位ごとにコミットする"},
    {"id": "DP-03", "topic": "排他", "method": "楽観ロック", "decision": "読んだ版と比べて更新する。0 件なら VERSION_CONFLICT"},
    {"id": "DP-04", "topic": "排他", "method": "悲観ロック", "decision": "SELECT … FOR UPDATE で取る。5 秒で LOCK_TIMEOUT"},
    {"id": "DP-05", "topic": "排他", "method": "悲観ロック", "decision": "ジョブはアドバイザリロック（pg_try_advisory_lock）。超えたら DP-04 と同じ 503"},
]}
ORDER = {"id": "EN-001", "name": "注文", "states": {"field": "取込状態", "transitions": [
    {"from": "受付", "to": "取込済み"}, {"from": "受付", "to": "取込エラー"}, {"from": "取込エラー", "to": "修正済み"}]}}


def fn(fid, errors=(), steps=(), tx=None, prot=None):
    be = {"steps": list(steps)}
    if tx:
        be["transaction"] = tx
    if prot:
        be["protection"] = prot
    return {"id": fid, "name": f"機能{fid[-1]}", "errors": list(errors), "backend": be}


class Repo:
    def __init__(self, fns, batches=(), tests=(), arch=ARCH, ents=(ORDER,)):
        self.docs = {"functions.yaml": {"items": fns}, "batches.yaml": {"items": list(batches)},
                     "integration-tests.yaml": {"items": list(tests)}, "architecture.yaml": arch}
        self.entities = {e["id"]: e for e in ents}

    def d(self, name):
        return self.docs.get(name) or {}

    def dp(self, name):
        return f"docs/02-design/{name}"


def codes(repo):
    return [(k, m) for r in DC.rows(repo) for k, _, m in r["findings"]]


def test_同じエラーコードで_機能とテストが同じ状態の列の違う値を書くと_a():
    f = fn("FN-006", errors=[{"code": "LOCK_TIMEOUT", "when": "行を取れない", "action": "その注文をロールバックし、受付のまま次の回に取り直す"}],
           steps=[{"kind": "読む", "what": "医療機関の行を取る", "protection": "DP-04"}])
    it = {"id": "IT-05", "fn": ["FN-005", "FN-006"], "patterns": [
        {"id": "P14", "name": "行を取れない注文", "error": "LOCK_TIMEOUT", "expected": ["注文は取込エラー（理由 処理の失敗）になる"]}]}
    got = codes(Repo([f], tests=[it]))
    assert [k for k, _ in got] == ["a"]
    assert "「受付」" in got[0][1] and "「取込エラー」" in got[0][1] and "IT-05 P14" in got[0][1]
    # 同じ扱いなら出さない。「受付の番号」「受付結果」は状態として読まない
    ok = fn("FN-006", errors=[{"code": "LOCK_TIMEOUT", "when": "行を取れない", "action": "取込エラーにして受付の番号と受付結果を残す"}],
            steps=[{"kind": "読む", "what": "医療機関の行を取る", "protection": "DP-04"}])
    assert codes(Repo([ok], tests=[it])) == []


def test_同じシナリオの別の機能の扱いと合うパターン_括弧の注記_送り直しの後の節は比べない():
    a = fn("FN-001", errors=[{"code": "MASTER_NOT_FOUND", "when": "無い", "action": "登録しない（要件の「保留にする」との違いは回答待ち）"}])
    b = fn("FN-006", errors=[{"code": "MASTER_NOT_FOUND", "when": "無い", "action": "その注文を取込エラーにする"},
                             {"code": "SEND_FAILED", "when": "置けない", "action": "3 回まで置き直し、続けて失敗したら取込エラーにする"}])
    it = {"id": "IT-05", "fn": ["FN-001", "FN-006"], "patterns": [
        {"id": "P2", "error": "MASTER_NOT_FOUND", "expected": ["注文は取込エラー"]},
        {"id": "P9", "error": "SEND_FAILED", "expected": ["3 回目で置け、注文は取込済み"]}]}
    assert codes(Repo([a, b], tests=[it])) == []


def test_機能とバッチでトランザクションの単位が違うと_b():
    f = fn("FN-005", tx="ファイル 1 本の受け取りの記録と注文の作成を 1 つのトランザクションにする")
    bt = {"id": "BT-01", "name": "EDI注文取込", "fn": ["FN-005"],
          "process": ["ファイルを集める", "注文 1 件（病院 ＋ 相手伝票番号）ずつ、次の手順を 1 つのトランザクションで行う"]}
    got = codes(Repo([f], batches=[bt]))
    assert [k for k, _ in got] == ["b"] and "「ファイル」" in got[0][1] and "「注文」" in got[0][1]
    same = fn("FN-006", tx="注文 1 件ずつコミットする")
    assert codes(Repo([same], batches=[dict(bt, fn=["FN-006"])])) == []


def test_段の排他のやり方が引く_DP_に無い_待つのに行を取らないと_c():
    f = fn("FN-023", steps=[
        {"kind": "更新", "what": "訂正で明細を直す", "protection": "DP-03", "detail": "版で守る。締めの途中は締めが行を持つので待つ（5 秒）"},
        {"kind": "読む", "what": "請求先の行を取る", "protection": "DP-03", "detail": "FOR UPDATE で取る"},
        {"kind": "読む", "what": "預託在庫の行を取る", "protection": "DP-04", "detail": "主キーの昇順に FOR UPDATE。待つのは 5 秒まで"}])
    got = codes(Repo([f]))
    assert [k for k, _ in got] == ["c", "c"]
    assert "段 1" in got[0][1] and "待つ" in got[0][1] and "DP-03" in got[0][1]
    assert "段 2" in got[1][1] and "行を取る（FOR UPDATE）" in got[1][1]         # 楽観ロックの DP で FOR UPDATE と書く
    # 「待たせる」は相手を待たせる側の文（この段が待つのではない）なので c は出さない（相手の段は点検表の人の項目で見る）
    g = fn("FN-025", steps=[{"kind": "読む", "what": "請求先の行を取る", "protection": "DP-04", "detail": "FOR UPDATE で取り、訂正をコミットまで待たせる"}])
    assert codes(Repo([g])) == []


def test_DP_が出すエラーのコードなのに_その_DP_を引かないと_d():
    f = fn("FN-009", errors=[{"code": "LOCK_TIMEOUT", "when": "行を取れない", "action": "ロールバックする"},
                             {"code": "VERSION_CONFLICT", "when": "版が違う", "action": "読み直させる"}],
           steps=[{"kind": "更新", "what": "承認を入れる", "protection": "DP-03"}])
    got = codes(Repo([f]))
    assert [k for k, _ in got] == ["d"] and "LOCK_TIMEOUT" in got[0][1] and "DP-04・DP-05" in got[0][1]   # 「DP-04 と同じ」の DP も出す側
    ok = fn("FN-009", errors=f["errors"], steps=f["backend"]["steps"], prot=["DP-05"])
    assert codes(Repo([ok])) == []


def test_表は機能ごとにコードの扱い_バッチの扱い_単位を並べ_spec_check_は_D22():
    f = fn("FN-025", errors=[{"code": "CLOSING_ERROR", "when": "途中で止まった", "action": "エラーにして知らせる"}],
           tx="請求先 1 件ごとに請求を作る")
    bt = {"id": "BT-06", "name": "締め", "fn": ["FN-025"], "errors": [{"when": "法人一括の請求先に締め日区分の違う医療機関", "action": "締めずに知らせる"}]}
    md = DC.markdown(DC.rows(Repo([f], batches=[bt])))
    assert "| FN-025 | 機能5 | CLOSING_ERROR | FN-025 の扱い |" in md
    assert "（コードなし） | BT-06 の扱い | 法人一括" in md and "トランザクションの単位: 請求先" in md
    assert DC.markdown(DC.rows(Repo([f], batches=[bt])), gaps_only=True).count("\n") == 1   # 食い違いが無ければ見出しだけ
    assert graded(DC.check(Repo([fn("FN-009", errors=[{"code": "LOCK_TIMEOUT", "when": "x", "action": "y"}])]), "spec"), "spec")[0][:2] == ("error", "D22")


def test_設計がそろった原本では_D22_は出ない(tmp_path):
    root = make(tmp_path, _ready())
    rep = spec_check.run(root, "spec", False)
    assert [i for i in rep.items if i["code"] == "D22"] == []
