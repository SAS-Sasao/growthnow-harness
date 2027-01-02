"""機能要件（守る原則つき）: 誰が・いつ・何のためにを引く道具と、検査 FA1〜FA4（tools/function_anchor.py）。

検査は、誤りで鳴ることと、正しい物で鳴らないことを両方見る。範囲（project.yaml の anchor_businesses）の設定が無い案件では何も出さない。
原則の番号は、付けたら変えない・使い回さない（消した番号は principles_retired に残す）。ほかの文書が「機能の番号と原則の番号」の組で指すため。
"""
import re

import function_anchor as FA
import impact
import pytest
import spec_check
from anchor_case import BR, DEC, FEATURE, FN, FR, INQ, edit, freeze, git, project, setting

P2 = "      - number: 2\n        text: 同じ注文を 2 件にしない。\n        basis: [{name: 二重の登録, inquiry: [INQ-002]}]\n        status: 採用\n"
C2 = "      - {principle: 2, scenarios: [同じ注文を 2 回送っても 1 件になる], units: [UT-001]}\n"


UNCHOSEN = "FA2.採用"   # 人が選んだ原則がまだ無い機能の知らせ（誤りではないので found に数えない。下の「選んだ原則の無い機能」で見る）


def found(root, release=None):
    rep = spec_check.run(root, release, False)
    return [(i["level"], i["code"], i["msg"]) for i in rep.items if i["code"].startswith("FA") and i["rule"] != UNCHOSEN]


def msgs(root, code):
    return [m for _, c, m in found(root) if c == code]


def row(root, fid):
    return FA.load(root).row(fid)


def principle(n, text="守ること。", basis="[{name: 決め, decided_by: [DC-003]}]"):
    return f"      - {{number: {n}, text: {text}, basis: {basis}, status: 採用}}\n"


def check_of(n):
    return f"      - {{principle: {n}, units: [UT-001]}}\n"


# ---------------------------------------------------------------- 誰が・いつ・何のために
def test_業務フローの手順と業務要件から引く(tmp_path):
    r = row(project(tmp_path), "FN-001")
    assert r["work"] == ["電話の注文を登録（業務「受注」の受注受付）"]
    assert r["who"] == ["営業事務", "本社（13 名）・営業所（6 か所）"]   # 手順の担当と機能の使う人は同じ人なので 1 回だけ
    assert r["when"] == ["「医療機関が注文する」の後、注文の経路が「電話」のとき。", "山は 9〜11 時。利用時間は平日 7 時〜22 時。",
                         "出荷指示を送る前に、変更の連絡を受けたとき。"]
    assert r["why"] == ["入力の誤りによる誤出荷を減らす。", "目標: 誤出荷の件数を月 5 件以下"]


def test_システムの手順と人の手順が両方ある機能は_続けて条件をたどる(tmp_path):
    r = row(project(tmp_path), "FN-005")
    assert r["work"] == ["受注を確定する（業務「受注」の受注確認）", "与信の超過を承認する（業務「受注」の受注確認）"]
    assert r["who"] == ["システム（自動）", "経理の課長"]
    assert r["when"] == ["「電話の注文を登録」の後、「与信の限度を超えるか」が「超えない」のとき。",   # 問いの形の名前は「」で包む
                         "「Web で注文を出す」の後、「与信の限度を超えるか」が「超えない」のとき。", "「与信の超過を承認する」の後。",
                         "「電話の注文を登録」の後、「与信の限度を超えるか」が「超える」のとき。",
                         "「Web で注文を出す」の後、「与信の限度を超えるか」が「超える」のとき。"]
    assert r["why"] == ["回収できない売掛を増やさない。"]   # 目標が TBD のときは出さない


def test_括弧書きの付いた役割と_同じ人を二度出さない(tmp_path):
    """ステークホルダーの役割に括弧書きがあり、機能要件の使う人には無いとき、同じ人を 2 行にしない。別の人は残す。"""
    root = project(tmp_path, {"docs/01-requirements/02-business/stakeholders.yaml": [("role: 営業事務,", "role: 営業事務（受注の担当）,")]})
    assert row(root, "FN-001")["who"] == ["営業事務（受注の担当）", "本社（13 名）・営業所（6 か所）"]
    edit(root, FR, ("roles: [営業事務]\n", "roles: [営業事務, 営業]\n"))
    assert row(root, "FN-001")["who"][-1] == "営業"
    assert row(root, "FN-006")["who"] == ["営業事務（受注の担当）", "本社（13 名）・営業所（6 か所）"]   # 手順に出てこない機能も、同じ人の行から引く


@pytest.mark.parametrize("actor,want", [("経理の担当", "経理の担当"), ("外部の与信サービス", "外部の与信サービス"), ("AR-01", "システム（自動）"),
                                        ("営業事務", "営業事務")])
def test_名簿に無い担当の名前は_そのまま出す(tmp_path, actor, want):
    """「システム（自動）」にするのは、システムの構成の ID のときだけ。人の名前をシステムと言い換えない。"""
    root = project(tmp_path, {BR: [("actor: SH-01, means: screen, fn: [FN-001]", f"actor: {actor}, means: screen, fn: [FN-001]")]})
    assert row(root, "FN-001")["who"][0] == want


def test_手順に出てこない機能は_いつを機能要件から引く(tmp_path):
    root = project(tmp_path)
    r = row(root, "FN-006")
    assert r["when"] == ["医療機関から問合せを受けたとき。", "山は 9〜11 時。利用時間は平日 7 時〜22 時。"]
    assert r["who"][0] == "営業事務" and r["work"] == ["業務「受注」（業務フローの手順には出てこない）"]
    assert found(root) == []


def test_業務要件が_2_つ以上で手順から決まらないときは_主の要件を書く(tmp_path):
    root = project(tmp_path, {BR: [("fn: [FN-001], ref: BR-001", "fn: [FN-001]")]})
    assert row(root, "FN-001")["why"] == []
    assert len(msgs(root, "FA1")) == 1 and "FN-001" in msgs(root, "FA1")[0] and "main_br" in msgs(root, "FA1")[0]
    edit(root, FR, ("br: [BR-001, BR-002]", "br: [BR-001, BR-002]\n    main_br: BR-002"))
    assert row(root, "FN-001")["why"] == ["回収できない売掛を増やさない。"] and found(root) == []
    edit(root, FR, ("main_br: BR-002", "main_br: BR-007"))
    assert any("BR-007" in m and "br に無い" in m for m in msgs(root, "FA1"))


# ---------------------------------------------------------------- 根拠の呼び方
@pytest.mark.parametrize("basis,want", [
    ("[{name: 単価の承認, inquiry: [INQ-001]}]", "発注元の回答（単価の承認）"),
    ("[{name: 単価の承認, decided_by: [DC-001]}]", "発注元の回答（単価の承認）"),
    ("[{name: 二重の登録, inquiry: [INQ-002]}]", "開発側の仮置き（発注元の回答待ち）"),
    ("[{name: 二重の登録, decided_by: [DC-002]}]", "開発側の仮置き（発注元の回答待ち）"),
    ("[{name: 単価の承認, inquiry: [INQ-001]}, {name: 直した後の知らせ, decided_by: [DC-002]}]",
     "発注元の回答（単価の承認）。\n直した後の知らせは開発側の仮置き"),
    ("[{name: 受付の番号, decided_by: [DC-003]}]", "開発側の決め（受付の番号）"),
    ("[{name: 提案依頼書の業務の章, source: [RFP-001]}]", "発注元の文書（提案依頼書の業務の章）")])
def test_根拠は問合せと決定の状態から呼び方を決める(tmp_path, basis, want):
    root = project(tmp_path, {FR: [("[{name: 契約の単価の承認, inquiry: [INQ-001], decided_by: [DC-001]}]", basis)]})
    assert row(root, "FN-001")["principles"][0]["basis"] == want


def test_問合せに回答があっても_決定が仮置きなら仮置きと呼ぶ(tmp_path):
    """回答済の問合せ（INQ-001）を根拠にした決定でも、決定の文の頭が「仮置き」なら、発注元の回答とは言わない。"""
    root = project(tmp_path, {DEC: [("decision: 仮置き。後から直した人に知らせる, decided_on: 2027-01-08, decided_by: 開発側, basis: [INQ-002]",
                                     "decision: 仮置き。後から直した人に知らせる, decided_on: 2027-01-08, decided_by: 開発側, basis: [INQ-001]")],
                              FR: [("[{name: 二重の登録, inquiry: [INQ-002]}]", "[{name: 直した後の知らせ, decided_by: [DC-002]}]")]})
    assert row(root, "FN-001")["principles"][1]["basis"] == "開発側の仮置き（発注元の回答待ち）"
    edit(root, DEC, ("decision: 仮置き。後から", "decision: 後から"))
    assert row(root, "FN-001")["principles"][1]["basis"] == "発注元の回答（直した後の知らせ）"


def test_回答が反映されると_仮置きの表示が消える(tmp_path):
    root = project(tmp_path)
    assert row(root, "FN-001")["principles"][1]["basis"] == "開発側の仮置き（発注元の回答待ち）"
    edit(root, INQ, ("status: 仮置き", "status: 回答済"))
    assert row(root, "FN-001")["principles"][1]["basis"] == "発注元の回答（二重の登録）"


def test_人が選んだ原則だけなら_chosen_になる(tmp_path):
    root = project(tmp_path)
    assert row(root, "FN-001")["chosen"] is True
    edit(root, FR, (P2, P2.replace("採用", "案")))
    assert row(root, "FN-001")["chosen"] is False
    edit(root, FR, ("        status: 案\n", ""))   # 書いていなければ、まだ選ばれていない
    assert row(root, "FN-001")["chosen"] is False


# ---------------------------------------------------------------- 範囲
def test_正しい原本では何も出ない(tmp_path):
    root = project(tmp_path)
    assert found(root) == [] and found(root, "spec") == []


@pytest.mark.parametrize("businesses", [None, "[]"])
def test_範囲の設定が無い案件では_誤りがあっても何も出さない(tmp_path, businesses):
    root = project(tmp_path, {FR: [("number: 2", "number: 1"), ("when: [医療機関から問合せを受けたとき]", "volume: 少し")]}, businesses)
    assert found(root) == [] and found(root, "spec") == []


def test_範囲の外の業務の機能は見ない(tmp_path):
    root = project(tmp_path)   # 医療機関登録（FN-004）は、いつも何のためにも引けない
    assert found(root) == []
    setting(root, "[受注, 医療機関マスタ]")
    assert {re.search(r"FN-\d+", m).group() for m in msgs(root, "FA1")} == {"FN-004"}


@pytest.mark.parametrize("businesses,word", [("[受注, 受註]", "受註"), ("受注", "並び")])
def test_範囲の業務の名前の書き誤りは止める(tmp_path, businesses, word):
    root = project(tmp_path, None, businesses)
    assert any(word in m for m in msgs(root, "FA1"))
    assert ("error", "FA1") in {(lv, c) for lv, c, _ in found(root, "spec")}


# ---------------------------------------------------------------- FA1
def test_いつが引けず書いてもいない機能は_設計の凍結で止める(tmp_path):
    root = project(tmp_path, {FR: [(", when: [医療機関から問合せを受けたとき]", "")]})
    (m,) = msgs(root, "FA1")
    assert "FN-006" in m and "いつ" in m and "when" in m
    assert [lv for lv, _, _ in found(root)] == ["warn"] and [lv for lv, _, _ in found(root, "spec")] == ["error"]


def test_誰がと何のためにが無いときも出す(tmp_path):
    root = project(tmp_path, {FR: [("br: [BR-001], roles: [営業事務], description: 受注を探す", "br: [BR-001], description: 受注を探す")],
                              BR: [("    purpose: 入力の誤りによる誤出荷を減らす\n", "")]})
    got = msgs(root, "FA1")
    assert any("FN-006" in m and "誰が" in m and "何のために" in m for m in got)
    assert any("FN-001" in m and "何のために" in m and "誰が" not in m for m in got)


# ---------------------------------------------------------------- FA2: 件数・番号・根拠
@pytest.mark.parametrize("n,bad", [(0, False), (5, False), (6, True)])
def test_原則は_5_つまで(tmp_path, n, bad):
    root = project(tmp_path)
    t = (root / FR).read_text(encoding="utf-8")
    a, b = t.index("    principles:\n"), t.index("  - {id: FN-005")
    (root / FR).write_text(t[:a] + ("    principles:\n" + "".join(principle(i) for i in range(1, n + 1)) if n else "") + t[b:], encoding="utf-8")
    t = (root / FN).read_text(encoding="utf-8")
    a, b = t.index("    principle_checks:\n"), t.index("  - {id: FN-005")
    (root / FN).write_text(t[:a] + ("    principle_checks:\n" + "".join(check_of(i) for i in range(1, n + 1)) if n else "") + t[b:], encoding="utf-8")
    assert len(row(root, "FN-001")["principles"]) == n
    got = found(root, "spec")
    assert [(lv, c) for lv, c, _ in got] == ([("error", "FA2")] if bad else [])
    assert not bad or "5" in got[0][2]


@pytest.mark.parametrize("pairs,word", [
    ([("number: 2", "number: 1")], "重な"),
    ([("number: 2", "number: 3")], "2 が無い"),                      # 番号の欠け（消した記録も無い）
    ([("number: 2", "number: 二")], "1 からの数"),
    ([("      - number: 2\n        text", "      - text")], "1 からの数"),
    ([("[{name: 二重の登録, inquiry: [INQ-002]}]", "[]")], "根拠"),
    ([("[{name: 二重の登録, inquiry: [INQ-002]}]", "[{name: 二重の登録}]")], "根拠"),   # 名前だけでは、だれの決めかをたどれない
    ([("text: 同じ注文を 2 件にしない。", "text: ''")], "文"),
    ([("status: 採用\n  - {id: FN-005", "status: 承認\n  - {id: FN-005")], "status")])
def test_原則の番号と根拠の誤りは_設計の凍結で止める(tmp_path, pairs, word):
    root = project(tmp_path, {FR: pairs})
    got = [m for m in msgs(root, "FA2")]
    assert got and any(word in m and "FN-001" in m for m in got), got
    assert ("error", "FA2") in {(lv, c) for lv, c, _ in found(root, "spec")}


@pytest.mark.parametrize("value", ["[二重に登録しない, 書き換えない]", "二重に登録しない", "{number: 1, text: 二重に登録しない}"])
def test_書き方を誤った原則を_黙って捨てない(tmp_path, value):
    """文だけを並べた・並びにしていない原則は、文書に「まだ決めていない」と出る。確かめ方も無いと、ほかの検査では気づけない。"""
    root = project(tmp_path)
    put(root, cut((root / FR).read_text(encoding="utf-8"), "    principles:\n").replace("  - {id: FN-005", f"    principles: {value}\n  - {{id: FN-005", 1),
        cut((root / FN).read_text(encoding="utf-8"), "    principle_checks:\n"))
    got = found(root, "spec")
    assert any((lv, c) == ("error", "FA2") and "FN-001" in m and "principles の書き方" in m for lv, c, m in got), got


@pytest.mark.parametrize("rel,pairs,code,word", [
    (FR, [(P2, P2 + "      - 書き換えない\n")], "FA2", "principles"),   # 一部の行だけの誤り
    (FR, [("    principles:\n", "    principles_retired: [2 番はやめた]\n    principles:\n")], "FA2", "principles_retired"),
    (FR, [("[{name: 二重の登録, inquiry: [INQ-002]}]", "[{name: 二重の登録, inquiry: [INQ-002]}, 電話での確認]")], "FA2", "basis"),
    (FN, [(C2, C2 + "      - UT-001\n")], "FA3", "principle_checks")])
def test_並びの中の書き方を誤った行も出す(tmp_path, rel, pairs, code, word):
    root = project(tmp_path, {rel: pairs})
    (m,) = msgs(root, code)
    assert "FN-001" in m and word in m


def test_消した原則は欠番にし_ほかを詰めない(tmp_path):
    root = project(tmp_path)
    one = re.search(r"      - number: 1\n(?:        .*\n)+", (root / FR).read_text(encoding="utf-8")).group()
    edit(root, FR, (one, ""), ("    principles:\n", "    principles_retired: [{number: 1, reason: 単価の決めが契約の側に移った}]\n    principles:\n"))
    edit(root, FN, ("      - {principle: 1, scenarios: [契約の単価を当てる], gap: 書き換えられないことを見るテストは無い}\n", ""))
    assert found(root) == []
    assert [p["label"] for p in row(root, "FN-001")["principles"]] == ["原則 2"]   # 番号は残る


@pytest.mark.parametrize("retired,word", [
    ("[{number: 2, reason: やめた}]", "使い回"),              # 欠番の番号を、生きている原則が使っている
    ("[{number: 3}]", "理由"), ("[{reason: やめた}]", "1 からの数")])
def test_欠番の記録の誤り(tmp_path, retired, word):
    root = project(tmp_path, {FR: [("    principles:\n", f"    principles_retired: {retired}\n    principles:\n")]})
    assert any(word in m for m in msgs(root, "FA2"))


def test_並べ替えても番号は残り_検査も鳴らない(tmp_path):
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, (P2, ""), ("    principles:\n", "    principles:\n" + P2))
    assert found(root) == [] and [p["label"] for p in row(root, "FN-001")["principles"]] == ["原則 2", "原則 1"]


def test_前の版と比べて_いちばん後ろの番号を黙って消したら出す(tmp_path):
    """今の原本だけでは、いちばん大きい番号を消したことが分からない（1 から続いて見える）。凍結の版と比べる。"""
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, (P2, ""))
    edit(root, FN, (C2, ""))
    (m,) = msgs(root, "FA2")
    assert "FN-001" in m and "原則 2" in m and "principles_retired" in m
    edit(root, FR, ("    principles:\n", "    principles_retired: [{number: 2, reason: 別の機能に移した}]\n    principles:\n"))
    assert found(root) == []


def test_前の版と比べて_番号の付け替えと使い回しを出す(tmp_path):
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, ("number: 1", "number: 9"), ("number: 2", "number: 1"), ("number: 9", "number: 2"))
    edit(root, FN, ("principle: 1", "principle: 9"), ("principle: 2", "principle: 1"), ("principle: 9", "principle: 2"))
    assert any("付け替え" in m for m in msgs(root, "FA2"))


def test_前の版で欠番にした番号は_記録を消しても使い回せない(tmp_path):
    root = project(tmp_path, {FR: [(P2, ""), ("    principles:\n", "    principles_retired: [{number: 2, reason: やめた}]\n    principles:\n")],
                              FN: [(C2, "")]})
    freeze(root)
    assert found(root) == []
    edit(root, FR, ("    principles_retired: [{number: 2, reason: やめた}]\n", ""), ("    principles:\n", "    principles:\n" + P2))
    edit(root, FN, ("    principle_checks:\n", "    principle_checks:\n" + C2))
    assert any("使い回" in m for m in msgs(root, "FA2"))


def test_文だけを直しても_番号の検査は鳴らない(tmp_path):
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, ("同じ注文を 2 件にしない。", "同じ注文を二重に登録しない。"))
    assert found(root) == []


def on_main(root):
    """今の commit を origin/main の先端にする。"""
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


THIRD = {FR: (P2, P2 + principle(3)), FN: (C2, C2 + check_of(3))}


def test_欠番の記録を黙って消したら出す(tmp_path):
    root = project(tmp_path, {FR: [(P2, ""), ("    principles:\n", "    principles_retired: [{number: 2, reason: やめた}]\n    principles:\n")],
                              FN: [(C2, "")]})
    freeze(root)
    edit(root, FR, ("    principles_retired: [{number: 2, reason: やめた}]\n", ""))
    (m,) = msgs(root, "FA2")
    assert "FN-001" in m and "原則 2" in m and "欠番の記録" in m


def test_凍結の後に_main_へ入った原則を_枝で黙って消したら出す(tmp_path):
    """凍結の版には無い原則 3 は、origin/main と比べないと、消したことが分からない。"""
    root = project(tmp_path)
    freeze(root)
    for rel, pair in THIRD.items():
        edit(root, rel, pair)
    git(root, "commit", "-qam", "main に入れた")
    on_main(root)
    git(root, "switch", "-q", "-c", "work")
    assert found(root) == []
    for rel, (a, b) in THIRD.items():
        edit(root, rel, (b, a))
    (m,) = msgs(root, "FA2")
    assert "原則 3" in m and "origin/main" in m and "黙って" in m


@pytest.mark.parametrize("tag", [None, "spec/v2"], ids=["main に入った", "次の凍結まで済んだ"])
def test_取り込みの遅れた枝では_main_に後から入った原則を_消えたと言わない(tmp_path, tag):
    root = project(tmp_path)
    freeze(root)
    for rel, pair in THIRD.items():
        edit(root, rel, pair)
    git(root, "commit", "-qam", "main に入れた")
    if tag:
        freeze(root, tag)
    on_main(root)
    git(root, "switch", "-q", "-c", "work", "spec/v1")
    assert found(root) == []
    edit(root, FR, (P2, ""))   # 枝を切った所にあった原則を消したときは、今までどおり出す
    edit(root, FN, (C2, ""))
    (m,) = msgs(root, "FA2")
    assert "原則 2" in m and "黙って" in m


def test_履歴を浅く取った所でも_凍結の版とは比べる(tmp_path):
    """分かれ目が分からない（merge-base が無い）ときに、比べずに通さない。"""
    root = project(tmp_path)
    freeze(root)
    git(root, "switch", "-q", "--orphan", "shallow")   # 凍結の版と履歴がつながらない枝
    git(root, "checkout", "-q", "spec/v1", "--", ".")
    git(root, "commit", "-qam", "同じ中身")
    edit(root, FR, (P2, ""))
    edit(root, FN, (C2, ""))
    (m,) = msgs(root, "FA2")
    assert "原則 2" in m and "黙って" in m


# ---------------------------------------------------------------- 選んだ原則の無い機能（知らせるだけ）
def unchosen(root, release="spec"):
    rep = spec_check.run(root, release, False)
    rows = [i for i in rep.items if i["rule"] == UNCHOSEN]
    assert {i["level"] for i in rows} <= {"info"}   # 凍結を止めない
    return [(re.search(r"FN-\d+", i["msg"]).group(), i["msg"]) for i in rows]


def test_凍結の検査で_人が選んだ原則の無い機能を_1_行ずつ知らせる(tmp_path):
    root = project(tmp_path)
    got = unchosen(root)
    assert [f for f, _ in got] == ["FN-005", "FN-006"] and all("まだ決めていない" in m for _, m in got)
    assert unchosen(root, None) == []   # 作業中は言わない
    edit(root, FR, (P2, P2.replace("採用", "案")))
    assert [f for f, _ in unchosen(root)] == ["FN-005", "FN-006"]   # 1 つでも選んであれば言わない
    edit(root, FR, ("status: 採用", "status: 案"))
    got = dict(unchosen(root))
    assert sorted(got) == ["FN-001", "FN-005", "FN-006"] and "案" in got["FN-001"] and "まだ決めていない" not in got["FN-001"]


@pytest.mark.parametrize("businesses", [None, "[]", "[医療機関マスタ]"])
def test_範囲の外の機能に原則が無いことは知らせない(tmp_path, businesses):
    assert {f for f, _ in unchosen(project(tmp_path, None, businesses))} <= {"FN-004"}


def test_案から選ばなかった原則を欠番にすれば_凍結の検査を通る(tmp_path):
    """案 5 つから 1・3・5 を選ぶ。選ばなかった 2・4 は行を消すだけだと番号の欠けになるので、理由と一緒に欠番に残す。"""
    root = project(tmp_path)
    fr, fn = ((root / rel).read_text(encoding="utf-8") for rel in (FR, FN))
    kept = "    principles:\n" + "".join(principle(i) for i in (1, 3, 5))
    retired = "    principles_retired: [{number: 2, reason: 選ばなかった}, {number: 4, reason: 選ばなかった}]\n"
    end = "  - {id: FN-005"
    checks = "    principle_checks:\n" + "".join(check_of(i) for i in (1, 3, 5))
    put(root, cut(fr, "    principles:\n").replace(end, kept + end, 1), cut(fn, "    principle_checks:\n").replace(end, checks + end, 1))
    assert len(msgs(root, "FA2")) == 2
    edit(root, FR, (kept, kept + retired))
    assert found(root, "spec") == []


# ---------------------------------------------------------------- FA3: 確かめ方
@pytest.mark.parametrize("pairs,word", [
    ([(C2, "")], "原則 2"),                                                           # 確かめ方の行が無い
    ([("scenarios: [同じ注文を 2 回送っても 1 件になる], units: [UT-001]", "gap: まだ無い")], "原則 2"),   # 無いと書いただけ
    ([("同じ注文を 2 回送っても 1 件になる]", "同じ注文を 3 回送っても 1 件になる]")], "同じ注文を 3 回送っても 1 件になる"),
    ([("UT-001", "UT-999")], "UT-999"),
    ([("principle: 2", "principle: 7")], "原則 7")])
def test_確かめ方の無い原則と_実在しないテストは_設計の凍結で止める(tmp_path, pairs, word):
    root = project(tmp_path, {FN: pairs})
    assert any(word in m and "FN-001" in m for m in msgs(root, "FA3")), found(root)
    assert ("error", "FA3") in {(lv, c) for lv, c, _ in found(root, "spec")}


def test_シナリオの名前が変わったら_実在しないと出る(tmp_path):
    root = project(tmp_path)
    edit(root, FEATURE, ("シナリオ: 契約の単価を当てる", "シナリオ: 契約単価を当てる"))
    assert any("契約の単価を当てる" in m for m in msgs(root, "FA3"))


# ---------------------------------------------------------------- FA4: 凍結の後の変更
def changed(root, **kw):
    return [(c["fn"], c["item"]) for c in FA.changes(root, **kw)["items"]]


def test_凍結の後に_目的と原則と決まりが変わったら出す(tmp_path):
    root = project(tmp_path)
    freeze(root)
    assert changed(root) == []
    edit(root, BR, ("purpose: 回収できない売掛を増やさない", "purpose: 与信の審査を早くする"))
    edit(root, FR, ("同じ注文を 2 件にしない。", "同じ注文は 1 件にまとめる。"), ("与信の限度との比べを通す]", "与信の残りとの比べを通す]"))
    assert changed(root) == [("FN-001", "守る原則"), ("FN-001", "決まり"), ("FN-005", "何のために")]
    got = {c["item"]: c for c in FA.changes(root)["items"] if c["fn"] == "FN-001"}
    assert got["守る原則"]["was"] == ["原則 2: 同じ注文を 2 件にしない。"] and got["守る原則"]["now"] == ["原則 2: 同じ注文は 1 件にまとめる。"]
    assert changed(root, fns=["FN-005"]) == [("FN-005", "何のために")]


def test_注記だけ_言い換えだけ_並べ替えだけの変更では出さない(tmp_path):
    root = project(tmp_path)
    freeze(root)
    edit(root, INQ, ("status: 仮置き", "status: 回答済"))
    edit(root, FR, ("status: 採用", "status: 案"), ("与信の限度との比べを通す]", "掛けの上限との比べを通す]"))
    (root / "docs/00-project/renames.yaml").write_text("state_values: [{old: 与信の限度, new: 掛けの上限}]\n", encoding="utf-8")
    edit(root, FR, ("与信の限度を超えたら保留にする", "掛けの上限を超えたら保留にする"))
    edit(root, FR, ("[単価は契約の単価を当てる。手で書き換えない, 掛けの上限との比べを通す]", "[掛けの上限との比べを通す, 単価は契約の単価を当てる。手で書き換えない]"))
    assert changed(root) == []


def test_名前の対応表は比べるときだけに使い_出す文は原本のまま(tmp_path):
    root = project(tmp_path)
    (root / "docs/00-project/renames.yaml").write_text("tables: [{old_name: 注文, new_name: 注文ヘッダ}]\n", encoding="utf-8")
    freeze(root)
    edit(root, FR, ("同じ注文を 2 件にしない。", "同じ注文は 1 件にまとめる。"))
    (c,) = FA.changes(root)["items"]
    assert c["was"] == ["原則 2: 同じ注文を 2 件にしない。"] and c["now"] == ["原則 2: 同じ注文は 1 件にまとめる。"]


def test_今の凍結の版に範囲の設定が無ければ_比べない(tmp_path):
    """範囲の設定を入れる前に凍結した版との差では鳴らさない。次の凍結から効く。"""
    root = project(tmp_path, None, None)
    freeze(root, "spec/v2")
    setting(root, "[受注]")
    edit(root, FR, ("与信の限度との比べを通す]", "与信の残りとの比べを通す]"))
    res = FA.changes(root)
    assert res["items"] == [] and res["tag"] == "spec/v2" and "次の凍結" in res["note"]
    freeze(root, "spec/v10")   # 版の番号は数として比べる
    edit(root, FR, ("与信の残りとの比べを通す]", "与信の限度との比べを通す]"))
    assert FA.changes(root)["tag"] == "spec/v10" and changed(root) == [("FN-001", "決まり")]


def test_凍結の版が無ければ比べない(tmp_path):
    root = project(tmp_path)
    assert FA.changes(root)["items"] == []
    git(root, "init", "-q")
    assert FA.changes(root)["items"] == [] and FA.changes(root)["tag"] is None


# ---------------------------------------------------------------- 実装の担当が読む出力
def test_凍結した版の機能要件を_作業中の変更に関わらず読める(tmp_path, capsys):
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, ("同じ注文を 2 件にしない。", "作業中の書き換え。"))
    assert FA.main(["show", "FN-001", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "spec/v1" in out and "同じ注文を 2 件にしない。" in out and "作業中の書き換え" not in out
    for t in ("誰が", "いつ", "何のために", "原則 1", "決まり 2", "例外 1", "契約の単価を当てる", "UT-001", "開発側の仮置き（発注元の回答待ち）"):
        assert t in out, t
    assert FA.main(["show", "--feature", "main/order", "--ref", "作業ツリー", "--root", str(root)]) == 0   # feature のタグの機能を全部
    assert "作業中の書き換え。" in capsys.readouterr().out
    assert FA.main(["show", "FN-999", "--root", str(root)]) == 2


def test_差の出力は_知らせるだけで止めない(tmp_path, capsys):
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, ("同じ注文を 2 件にしない。", "同じ注文は 1 件にまとめる。"))
    assert FA.main(["diff", "--feature", "main/order", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "FA4" in out and "FN-001" in out and "同じ注文は 1 件にまとめる。" in out
    assert FA.main(["diff", "FN-006", "--root", str(root)]) == 0
    assert "変わっていない" in capsys.readouterr().out


def test_決定の参照は台帳にある物だけ(tmp_path):
    """根拠の ID は、ほかの参照と同じ検査（Y3: 実在しない ID）に掛かる。"""
    root = project(tmp_path, {FR: [("decided_by: [DC-001]", "decided_by: [DC-099]")]})
    assert any(i["code"] == "Y3" and "DC-099" in i["msg"] for i in spec_check.run(root, None, False).items)
    assert (root / DEC).exists()


MORE_FR = ("  - {id: FN-006,", "  - {id: FN-007, name: 受注取消, kind: 機能, br: [BR-001], roles: [営業事務], description: 取り消す, when: [取消の連絡を受けたとき],"
           " principles: [{number: 1, text: 送った後は取り消さない。, basis: [{name: 決め, decided_by: [DC-003]}], status: 採用}]}\n  - {id: FN-006,")
MORE_FN = ("  - {id: FN-006,", "  - {id: FN-007, name: 受注取消, input: [受注番号], output: [状態], process: [消す], screens: [SC-03],"
           " principle_checks: [{principle: 1, units: [UT-001]}]}\n  - {id: FN-006,")


def drop(root, fid):
    """1 行で書いた機能を、機能要件と機能一覧から消す。"""
    for rel in (FR, FN):
        p = root / rel
        p.write_text(re.sub(rf"  - \{{id: {fid}.*\n", "", p.read_text(encoding="utf-8")), encoding="utf-8")


def diff_out(capsys, root, *args):
    assert FA.main(["diff", *args, "--root", str(root)]) == 0
    return capsys.readouterr().out


def test_凍結の後に範囲の業務へ足した機能と消した機能を_1_行ずつ出す(tmp_path, capsys):
    root = project(tmp_path)
    freeze(root)
    edit(root, FR, MORE_FR)
    edit(root, FN, MORE_FN)
    drop(root, "FN-005")
    for args in ((), ("FN-005", "FN-007")):
        lines = [x for x in diff_out(capsys, root, *args).splitlines() if x.startswith("- ")]
        assert len(lines) == 2 and "変わっていない" not in "".join(lines), args
        (gone,), (more,) = ([x for x in lines if f in x] for f in ("FN-005", "FN-007"))
        assert "受注確定" in gone and "消した" in gone and "受注取消" in more and "足した" in more
    assert "変わっていない" in diff_out(capsys, root, "FN-006")


def test_原則のある機能を消したときも_消したの_1_行だけを出す(tmp_path):
    root = project(tmp_path, {FR: [MORE_FR], FN: [MORE_FN]})
    freeze(root)
    drop(root, "FN-007")
    assert [(c["fn"], c["name"]) for c in FA.changes(root)["items"]] == [("FN-007", "受注取消")]


@pytest.mark.parametrize("fid,word", [("FN-999", "無い"), ("FN-004", "範囲")])
def test_比べていない機能を_変わっていないと言わない(tmp_path, capsys, fid, word):
    """どちらの版にも無い機能と、範囲の外の業務の機能（医療機関登録）。"""
    root = project(tmp_path)
    freeze(root)
    out = diff_out(capsys, root, fid)
    assert fid in out and word in out and "変わっていない" not in out
    out = diff_out(capsys, root, "FN-006", fid)   # 比べた機能の結果も一緒に出す
    assert fid in out and "変わっていない" in out


def test_範囲に業務を足したときは_足した業務の機能も凍結の版と比べる(tmp_path):
    root = project(tmp_path)
    freeze(root)
    setting(root, "[受注, 医療機関マスタ]")
    assert changed(root) == []   # 凍結の版にもある機能なので、足したとは言わない
    edit(root, FR, ("description: 医療機関を登録する}", "description: 医療機関を登録する, rules: [番号は 1 つだけ]}"))
    assert changed(root) == [("FN-004", "決まり")]


@pytest.mark.parametrize("businesses", ["[受注]", None])
@pytest.mark.parametrize("what", ["show", "diff"])
def test_機能のタグの無い_feature_では_ほかの機能を出さずにそう言う(tmp_path, capsys, what, businesses):
    root = project(tmp_path, {FEATURE: [("@FN-001", "@SC-03")]}, businesses)
    freeze(root)
    edit(root, BR, ("purpose: 回収できない売掛を増やさない", "purpose: 与信の審査を早くする"))
    assert FA.main([what, "--feature", "main/order", "--root", str(root)]) == 0
    out, err = capsys.readouterr()
    assert "main/order" in out and "機能のタグ" in out and "FN-0" not in out + err
    FA.main([what, "FN-005", "--feature", "main/order", "--root", str(root)])   # 機能を一緒に名指ししたら、その機能だけを出す
    out = capsys.readouterr().out
    assert "FN-006" not in out and ("FN-005" in out or businesses is None)


# ---------------------------------------------------------------- 影響の確かめ（impact）: 欄を初めて書いただけか、その後の変更か
# 範囲は、最新の凍結の版（spec/vN）の project.yaml で見る。比べる版の既定は前回の設計が読んだ要件の版で、凍結の版より古いことがある
FN5 = ("description: 与信の内なら確定する}",
       "description: 与信の内なら確定する, principles: [{number: 1, text: 課長の承認なしに確定しない。, basis: [{name: 決め, decided_by: [DC-003]}]}]}")
AFTER = ("設計", "受け入れ", "単体テスト仕様")


def commit(root):
    if not (root / ".git").exists():
        git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "x")
    return git(root, "rev-parse", "HEAD")


def cut(text, start):
    """受注登録（FN-001）の行から、start で始まる所から行の終わりまでを除く。"""
    a, b = text.index(start), text.index("  - {id: FN-005")
    return text[:a] + text[b:]


def without_fields(root):
    """後から増えた欄を、機能要件と機能一覧から除く。元の (機能要件, 機能一覧) を返す。"""
    was = tuple((root / rel).read_text(encoding="utf-8") for rel in (FR, FN))
    put(root, cut(was[0], "    when: [出荷指示"), cut(was[1], "    principle_checks:\n"))
    return was


def put(root, fr, fn):
    (root / FR).write_text(fr, encoding="utf-8")
    (root / FN).write_text(fn, encoding="utf-8")


def impacts(root, ref, stage="設計", **kw):
    res = impact.run_stage(root, stage, ref, None, **kw)
    return {o["id"]: o["kind"] for o in res["origins"]}, len(res["pairs"]) + len(res["deferred"])


def read_by_design(root, sha):
    """前回の設計の実行の記録を置く（比べる版の既定になる）。"""
    p = root / "docs/00-project/runs/20261231-1000-design.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"read_versions: {{req: '{sha}'}}\n", encoding="utf-8")


def frozen_with_fields(tmp_path):
    """範囲も欄も無い版を設計が読み、範囲と欄を足して凍結した案件。(原本の場所, 凍結したときの機能要件と機能一覧)。"""
    root = project(tmp_path, None, None)
    was = without_fields(root)
    read_by_design(root, commit(root))
    setting(root, "[受注]")
    put(root, *was)
    return root, was


def test_初めて欄を入れたときは_どの段でも要確認にしない(tmp_path):
    root, _ = frozen_with_fields(tmp_path)
    for stage in AFTER:
        assert impacts(root, None, stage) == ({"FN-001": impact.ADDED}, 0), stage
    freeze(root)
    for stage in AFTER:   # 凍結した後も、中身が同じなら足しただけのまま
        assert impacts(root, None, stage) == ({"FN-001": impact.ADDED}, 0), stage


@pytest.mark.parametrize("earlier", [1, 2])
def test_前に凍結した案件が_版を上げた後で初めて欄を足しても_要確認にしない(tmp_path, earlier):
    """凍結の版に範囲の設定そのものが無い（道具を新しくする前に凍結した）案件。全部の機能に足しても、件数だけになる。"""
    root = project(tmp_path, None, None)
    was = without_fields(root)
    listed = ", when: [医療機関から問合せを受けたとき]"
    edit(root, FR, (listed, ""))   # 受注一覧の「いつ」も、まだ書いていない
    for n in range(1, earlier + 1):
        freeze(root, f"spec/v{n}")
    setting(root, "[受注]")
    put(root, *was)
    edit(root, FR, FN5, (listed, listed + ", principles_retired: []"))
    edit(root, FN, ("process: [確定する], screens: [SC-03]}", "process: [確定する], screens: [SC-03], principle_checks: [{principle: 1, units: [UT-001]}]}"))
    for ref in (None, "spec/v1"):
        for stage in AFTER:
            kinds, n = impacts(root, ref, stage)
            assert n == 0 and kinds == dict.fromkeys(("FN-001", "FN-005", "FN-006"), impact.ADDED), (ref, stage, kinds)
        got = {c["id"]: c["change"] for c in impact.run(root, ref, None)["changed"]}
        assert got == dict.fromkeys(("FN-001", "FN-005", "FN-006"), impact.ADDED)


@pytest.mark.parametrize("rel,pairs", [
    (FR, [("同じ注文を 2 件にしない。", "同じ注文でも 2 件として受ける。")]),
    (FR, [(P2, "")]),
    (FR, [(P2, P2 + principle(3))]),
    (FR, [("出荷指示を送る前に、変更の", "出荷の後でも、変更の")]),
    (FR, [("    when: [出荷指示を送る前に、変更の連絡を受けたとき]\n", "")]),
    (FR, [("br: [BR-001, BR-002]", "br: [BR-001, BR-002]\n    main_br: BR-002")])],
    ids=["文を反対の意味にした", "原則を消した", "原則を足した", "いつを変えた", "いつを消した", "主の業務要件を初めて書いた"])
def test_凍結の後の変更は_比べる版に欄が無くても要確認にする(tmp_path, rel, pairs):
    root, _ = frozen_with_fields(tmp_path)
    freeze(root)
    edit(root, rel, *pairs)
    for stage in AFTER:
        kinds, n = impacts(root, None, stage)
        assert kinds["FN-001"] == "中身" and n, stage
    assert {c["id"]: c["change"] for c in impact.run(root, None, None)["changed"]}["FN-001"] == "変えた"


def test_凍結の後に確かめ方を変えても_後の段を要確認にする(tmp_path):
    root, _ = frozen_with_fields(tmp_path)
    freeze(root)
    edit(root, FN, ("units: [UT-001]", "units: []"))
    for stage in AFTER[1:]:
        kinds, n = impacts(root, None, stage)
        assert kinds["FN-001"] == "中身" and n, stage


def test_凍結の後の状態だけの変更と言い換えは_要確認にしない(tmp_path):
    root, _ = frozen_with_fields(tmp_path)
    edit(root, FR, ("status: 採用", "status: 案"))
    freeze(root)
    edit(root, FR, ("status: 案", "status: 採用"), ("同じ注文を 2 件にしない。", "同じ受注票を 2 件にしない。"))
    (root / "docs/00-project/renames.yaml").write_text("state_values: [{old: 同じ注文, new: 同じ受注票}]\n", encoding="utf-8")
    assert impacts(root, None) == ({"FN-001": impact.ADDED}, 0)


@pytest.mark.parametrize("ref", ["spec/v1", None], ids=["凍結の版から", "範囲を書く前の版から"])
def test_範囲を書いて凍結した後に_初めて書いた原則は要確認にする(tmp_path, ref):
    root, _ = frozen_with_fields(tmp_path)
    freeze(root)
    edit(root, FR, FN5)
    kinds, n = impacts(root, ref)
    assert kinds["FN-005"] == "中身" and n
    assert kinds.get("FN-001", impact.ADDED) == impact.ADDED   # 変えていない機能は巻き込まない


def test_凍結の版で範囲の外だった業務は_初めて欄を足しても要確認にしない(tmp_path):
    root = project(tmp_path, None, "[医療機関マスタ]")
    was = without_fields(root)
    freeze(root)
    setting(root, "[受注, 医療機関マスタ]")
    put(root, *was)
    edit(root, FR, ("description: 医療機関を登録する}", "description: 医療機関を登録する, when: [契約したとき]}"))
    kinds, _ = impacts(root, None)
    assert kinds == {"FN-001": impact.ADDED, "FN-004": "中身"}


def test_設計の中で確かめ方を初めて書いても_凍結の前は要確認にしない(tmp_path):
    """範囲と原則を書いて設計に入ると、その入口の版が比べる版になる。確かめ方は、その後の設計で書く。"""
    root = project(tmp_path)
    fr, fn = without_fields(root)
    (root / FR).write_text(fr, encoding="utf-8")
    read_by_design(root, commit(root))
    (root / FN).write_text(fn, encoding="utf-8")
    for stage in AFTER[1:]:
        assert impacts(root, None, stage) == ({"FN-001": impact.ADDED}, 0), stage


def confirmed_then_added(tmp_path):
    """機能の説明を直して組を確認済にした後、欄を初めて書いた案件。(原本の場所, 比べる版, 確認済の数)。"""
    root = project(tmp_path, None, None)
    was = without_fields(root)
    ref = commit(root)
    say = ("description: 電話の注文を登録する", "description: 電話の注文を登録して知らせる")
    edit(root, FR, say)
    got = impact.run_stage(root, "設計", ref, None, record=True)
    for pair in got["pairs"] + got["deferred"]:
        impact.confirm(root, pair["id"], "確かめた人", "直さなくてよい")
    setting(root, "[受注]")
    put(root, *was)
    edit(root, FR, say)
    return root, ref, len(got["pairs"] + got["deferred"])


def test_確認済の組は_欄を初めて書いただけでは戻らない(tmp_path):
    root, ref, n = confirmed_then_added(tmp_path)
    ledger = (root / impact.REVIEWS).read_bytes()
    for record in (False, True):
        res = impact.run_stage(root, "設計", ref, None, record=record)
        assert (len(res["pairs"]), len(res["deferred"]), len(res["confirmed"])) == (0, 0, n) and n
        assert record or (root / impact.REVIEWS).read_bytes() == ledger   # 記録しないときは、記録のファイルを書き換えない


def test_記録した後は_比べる版が進んでも確認済が戻らず_次の変更では戻る(tmp_path):
    root, ref, n = confirmed_then_added(tmp_path)
    impact.run_stage(root, "設計", ref, None, record=True)
    now = commit(root)
    assert impacts(root, now) == ({}, 0)
    edit(root, FR, ("同じ注文を 2 件にしない。", "同じ注文でも 2 件として受ける。"))
    assert impacts(root, now) == ({"FN-001": "中身"}, n)


def test_確認済の組は_凍結の後に原則を変えたら戻る(tmp_path):
    root, ref, n = confirmed_then_added(tmp_path)
    freeze(root)
    edit(root, FR, ("同じ注文を 2 件にしない。", "同じ注文でも 2 件として受ける。"))
    assert impacts(root, ref) == ({"FN-001": "中身"}, n)


def test_空で置いた欄に初めて書いたときも_足しただけにする(tmp_path):
    root = project(tmp_path)
    fr = (root / FR).read_text(encoding="utf-8")
    (root / FR).write_text(cut(fr, "    principles:\n").replace("  - {id: FN-005", "    principles: []\n    principles_retired: []\n  - {id: FN-005", 1), encoding="utf-8")
    ref = commit(root)
    (root / FR).write_text(fr, encoding="utf-8")
    assert impacts(root, ref) == ({"FN-001": impact.ADDED}, 0)


def test_別のファイルの同じ名前の欄は_足しただけにしない(tmp_path):
    """除くのは機能要件と機能一覧の欄だけ。業務要件の行に when を足したら、今までどおり中身の変更にする。"""
    root = project(tmp_path)
    ref = commit(root)
    edit(root, BR, ("    purpose: 入力の誤りによる", "    when: 月末だけ行う\n    purpose: 入力の誤りによる"))
    assert impacts(root, ref)[0] == {"BR-001": "中身"}
    assert {c["id"]: c["change"] for c in impact.run(root, ref, None)["changed"]} == {"BR-001": "変えた"}


# ---------------------------------------------------------------- 影響の確かめ: 範囲を書いてから、初めて凍結するまでの間
# 凍結の版が無い間は、--record で「足しただけ」と判じた欄の指紋を記録（impact-reviews.yaml の added）に残し、次からはそれと比べる
FLIP = ("同じ注文を 2 件にしない。", "同じ注文でも 2 件として受ける。")


def recorded_with_fields(tmp_path):
    """欄の無い版を設計が読み、範囲と欄を書いて 3 つの段を記録した、まだ凍結していない案件。"""
    root, was = frozen_with_fields(tmp_path)
    for stage in AFTER:
        assert impacts(root, None, stage, record=True) == ({"FN-001": impact.ADDED}, 0), stage
    return root, was


@pytest.mark.parametrize("pairs", [
    [FLIP], [(P2, "")], [(P2, P2 + principle(3))],
    [("出荷指示を送る前に、変更の", "出荷の後でも、変更の")],
    [("    when: [出荷指示を送る前に、変更の連絡を受けたとき]\n", "")]],
    ids=["文を反対の意味にした", "原則を消した", "原則を足した", "いつを変えた", "いつを消した"])
def test_初めての凍結の前でも_記録した後の変更は要確認にする(tmp_path, pairs):
    root, _ = recorded_with_fields(tmp_path)
    edit(root, FR, *pairs)
    for stage in AFTER:
        kinds, n = impacts(root, None, stage)
        assert kinds["FN-001"] == "中身" and n, stage
    assert {c["id"]: c["change"] for c in impact.run(root, None, None)["changed"]}["FN-001"] == "変えた"


def test_記録した後に欄を全部消しても_要確認にする(tmp_path):
    """全部消すと比べる版と同じ中身に戻り、2 つの版の差には出ない。"""
    root, _ = recorded_with_fields(tmp_path)
    without_fields(root)
    for stage in AFTER:
        kinds, n = impacts(root, None, stage)
        assert kinds == {"FN-001": "中身"} and n, stage
    assert {c["id"]: c["change"] for c in impact.run(root, None, None)["changed"]} == {"FN-001": "変えた"}


def test_記録した後に確かめ方を変えたら_後の段を要確認にする(tmp_path):
    root, _ = recorded_with_fields(tmp_path)
    edit(root, FN, ("units: [UT-001]", "units: []"))
    assert impacts(root, None) == ({"FN-001": impact.ADDED}, 0)   # 設計の行は、設計の段の起点にならない
    for stage in AFTER[1:]:
        kinds, n = impacts(root, None, stage)
        assert kinds["FN-001"] == "中身" and n, stage


def test_記録した後の状態だけの変更と言い換えと_ほかの欄の初めての記入は_要確認にしない(tmp_path):
    root, _ = recorded_with_fields(tmp_path)
    edit(root, FR, ("status: 採用", "status: 案"), ("同じ注文を 2 件にしない。", "同じ受注票を 2 件にしない。"),
         ("br: [BR-001, BR-002]", "br: [BR-001, BR-002]\n    main_br: BR-001"))
    (root / "docs/00-project/renames.yaml").write_text("state_values: [{old: 同じ注文, new: 同じ受注票}]\n", encoding="utf-8")
    for stage in AFTER:
        assert impacts(root, None, stage) == ({"FN-001": impact.ADDED}, 0), stage


def gate(root):
    """設計の凍結の検査で、影響の要確認の組（OB5）が言うこと。"""
    return [(i["level"], i["msg"]) for i in spec_check.run(root, "spec", False).items if i["code"] == "OB5"]


def test_記録した後の変更は_確かめるまで関門を止め_確かめたら戻らず_元の文に戻したらまた出る(tmp_path):
    root, _ = recorded_with_fields(tmp_path)
    edit(root, FR, FLIP)
    impact.run_stage(root, "設計", None, None, record=True)
    assert [lv for lv, _ in gate(root)] == ["error"]   # 要確認が残る間は、設計の凍結を止める
    for stage in AFTER:
        res = impact.run_stage(root, stage, None, None, record=True)
        for pair in res["pairs"]:
            impact.confirm(root, pair["id"], "確かめた人", "直した")
    assert gate(root) == []
    for stage in AFTER:   # 確かめる操作で、欄の指紋の記録は消えない
        assert impacts(root, None, stage, record=True) == ({"FN-001": "中身"}, 0), stage
    edit(root, FR, FLIP[::-1])
    assert impacts(root, None)[1] > 0


def test_記録しなければ_欄の指紋は残らず_足しただけのままにする(tmp_path):
    root, _ = frozen_with_fields(tmp_path)
    impacts(root, None)
    assert not (root / impact.REVIEWS).exists()
    edit(root, FR, FLIP)
    assert impacts(root, None) == ({"FN-001": impact.ADDED}, 0)


def test_指紋の無い前の形の記録でも動き_次の記録から残る(tmp_path):
    root, ref, n = confirmed_then_added(tmp_path)
    ledger = root / impact.REVIEWS
    assert "added" not in impact._ledger(root)   # 範囲も欄も無い間の記録は、今までと同じ形
    assert impacts(root, ref)[1] == 0
    impact.run_stage(root, "設計", ref, None, record=True)
    assert {(x["origin"], x["file"], x["field"]) for x in impact._ledger(root)["added"]} == {("FN-001", FR, "when"), ("FN-001", FR, "principles")}
    before = ledger.read_bytes()
    impact.run_stage(root, "設計", ref, None, record=True)
    assert ledger.read_bytes() == before   # 2 回目で増えない
    edit(root, FR, FLIP)
    assert impacts(root, ref) == ({"FN-001": "中身"}, n)


def test_凍結した後は_記録の指紋より凍結の版を採る(tmp_path):
    root, _ = recorded_with_fields(tmp_path)
    edit(root, FR, FLIP)
    freeze(root)
    assert impacts(root, None) == ({"FN-001": impact.ADDED}, 0)
    edit(root, FR, FLIP[::-1])
    kinds, n = impacts(root, None)
    assert kinds["FN-001"] == "中身" and n


def swapped(text, first, second, end):
    """first で始まる行のまとまりと second で始まる行のまとまりを入れ替える。"""
    a = text.index(first)
    b = text.index(second, a)
    c = text.index(end, b)
    return text[:a] + text[b:c] + text[a:b] + text[c:]


def test_原則と確かめ方を並べ替えただけなら_変更に数えない(tmp_path):
    root, was = frozen_with_fields(tmp_path)
    freeze(root)
    put(root, swapped(was[0], "      - number: 1\n", "      - number: 2\n", "  - {id: FN-005"),
        swapped(was[1], "      - {principle: 1,", "      - {principle: 2,", "  - {id: FN-005"))
    assert (root / FR).read_text(encoding="utf-8") != was[0] and (root / FN).read_text(encoding="utf-8") != was[1]
    for stage in AFTER:
        assert impacts(root, "spec/v1", stage) == ({}, 0), stage
        assert impacts(root, None, stage) == ({"FN-001": impact.ADDED}, 0), stage
    assert impact.run(root, "spec/v1", None)["changed"] == []
    edit(root, FR, ("number: 1\n", "number: 9\n"), ("number: 2\n", "number: 1\n"), ("number: 9\n", "number: 2\n"))   # 番号の付け替えは変更に数える
    kinds, n = impacts(root, "spec/v1")
    assert kinds == {"FN-001": "中身"} and n


NO_TAG = "凍結の版（spec/vN）が手元に無い"


def test_凍結のタグが手元に無ければ_足しただけと数えたことに_1_行添える(tmp_path):
    """タグを取っていない写しでは、凍結の後の変更も「足しただけ」に見える。"""
    root, _ = frozen_with_fields(tmp_path)
    freeze(root)
    edit(root, FR, FLIP)
    say = lambda ref=None: (impact.stage_markdown(impact.run_stage(root, "設計", ref, None)), impact.to_markdown(impact.run(root, ref, None)))  # noqa: E731
    assert not any(NO_TAG in x for x in say())
    git(root, "tag", "-d", "spec/v1")
    assert all(x.count(NO_TAG) == 1 and "git fetch --tags" in x for x in say())
    now = commit(root)
    edit(root, FR, ("description: 電話の注文を登録する", "description: 電話の注文を登録して知らせる"))
    assert not any(NO_TAG in x for x in say(now))   # 足しただけと数えた物が無ければ言わない


# ---------------------------------------------------------------- 凍結の後に、文でなく扱いが変わったときの知らせ
def show_out(capsys, root, *args):
    assert FA.main(["show", *args, "--root", str(root)]) == 0
    return capsys.readouterr().out


def test_一部だけ採用のときは_案の原則にだけ案と付ける(tmp_path, capsys):
    root = project(tmp_path, {FR: [(P2, P2.replace("採用", "案"))]})
    out = show_out(capsys, root, "FN-001").splitlines()
    assert "守る原則" in out and any(x.startswith("- 原則 1: ") for x in out)
    assert any(x.startswith("- 原則 2（案。まだ人が選んでいない）: ") for x in out)
    edit(root, FR, ("status: 採用", "status: 案"))   # 全部が案なら、見出しに 1 回だけ
    out = show_out(capsys, root, "FN-001").splitlines()
    assert "守る原則（案。まだ人が選んでいない）" in out and sum("まだ人が選んでいない" in x for x in out) == 1


@pytest.mark.parametrize("a,b", [("案", "採用"), ("採用", "案")])
def test_凍結の後に採用が変わったら_1_行で知らせる(tmp_path, capsys, a, b):
    root = project(tmp_path, {FR: [(P2, P2.replace("採用", a))]})
    freeze(root)
    assert "変わっていない" in diff_out(capsys, root)
    edit(root, FR, (P2.replace("採用", a), P2.replace("採用", b)))
    out = diff_out(capsys, root)
    (line,) = [x for x in out.splitlines() if "原則 2" in x]
    assert "FN-001" in line and f"凍結した版では{a}" in line and f"いまは{b}" in line and "変わっていない" not in out
    assert "変わっていない" in diff_out(capsys, root, "FN-006")   # 名指しした機能に無ければ言わない
    edit(root, FR, FLIP)   # 文も変えたときは、両方を出す
    out = diff_out(capsys, root)
    assert "FA4" in out and FLIP[1] in out and f"いまは{b}" in out


@pytest.mark.parametrize("left", ["[]", None, "[医療機関マスタ]"])
def test_凍結の後に範囲から外した業務を_1_行で知らせる(tmp_path, capsys, left):
    root = project(tmp_path)
    freeze(root)
    setting(root, left)
    out = diff_out(capsys, root)
    (line,) = [x for x in out.splitlines() if "範囲" in x]
    assert "「受注」" in line and "外" in line and "変わっていない" not in out
    assert "「受注」" in diff_out(capsys, root, "FN-001")


def test_業務の名前を変えて範囲も直したときは_外したと言わない(tmp_path, capsys):
    root = project(tmp_path)
    freeze(root)
    setting(root, "[販売受注]")
    edit(root, BR, ("name: 受注\n", "name: 販売受注\n"))
    assert "範囲" not in diff_out(capsys, root)


def test_凍結の版を取り込んでいない枝では_消したと読ませない(tmp_path, capsys):
    root = project(tmp_path)
    was = without_fields(root)
    freeze(root, "req/v1")
    put(root, *was)
    freeze(root)
    assert "取り込" not in diff_out(capsys, root)
    edit(root, FR, FLIP)
    assert "取り込" not in diff_out(capsys, root)   # 今の枝に入っている版との差には添えない
    git(root, "commit", "-qam", "直した")
    git(root, "switch", "-q", "-c", "old", "req/v1")
    out = diff_out(capsys, root)
    lines = out.splitlines()
    at = next(i for i, x in enumerate(lines) if "spec/v1" in x and "取り込" in x)
    assert at < next(i for i, x in enumerate(lines) if x.startswith("- FN-001"))   # 差より先に言う


# ---------------------------------------------------------------- 書き方の誤り（1 つの値に、辞書や並びを書いた）
@pytest.mark.parametrize("value,bad", [("{a: b}", True), ("[{出荷の前: 変更の連絡}]", True), ("[[月末]]", True), ("月末", False), ("[月末, TBD]", False), ("[]", False)])
def test_いつを文で書いていなければ知らせる(tmp_path, value, bad):
    root = project(tmp_path, {FR: [("when: [出荷指示を送る前に、変更の連絡を受けたとき]", f"when: {value}")]})
    got = [m for m in msgs(root, "FA1") if "when" in m and "書き方" in m]
    assert bool(got) is bad and all("FN-001" in m for m in got)
    assert (("error", "FA1") in {(lv, c) for lv, c, _ in found(root, "spec")}) is bad


@pytest.mark.parametrize("value,bad", [("[BR-001]", True), ("{id: BR-001}", True), ("BR-001", False)])
def test_主の業務要件を_1_つの_ID_で書いていなければ知らせる(tmp_path, value, bad):
    root = project(tmp_path, {FR: [("br: [BR-001, BR-002]", f"br: [BR-001, BR-002]\n    main_br: {value}")]})
    got = [m for m in msgs(root, "FA1") if "main_br" in m]
    assert len(got) == bad and all("書き方" in m and "FN-001" in m for m in got)


def test_原則の文に辞書を書いたら知らせる(tmp_path):
    root = project(tmp_path, {FR: [("text: 同じ注文を 2 件にしない。", "text: {同じ注文: 2 件にしない}")]})
    (m,) = msgs(root, "FA2")
    assert "原則 2" in m and "書き方" in m


@pytest.mark.parametrize("rel,pairs", [
    (FN, [("principle: 2", "principle: 7")]), (FN, [("UT-001", "UT-999")]), (FN, [("同じ注文を 2 回送っても 1 件になる]", "無い名前]")]),
    (FR, [("text: 同じ注文を 2 件にしない。", "text: ")]), (FR, [("basis: [{name: 二重の登録, inquiry: [INQ-002]}]", "basis: []")]),
    (FR, [("basis: [{name: 二重の登録, inquiry: [INQ-002]}]", "basis: INQ-002")]), (FR, [(P2, P2.replace("採用", "決定"))])])
def test_検査の文の番号の後に空白を入れる(tmp_path, rel, pairs):
    got = [m for _, c, m in found(project(tmp_path, {rel: pairs})) if c in ("FA2", "FA3")]
    assert got and not [m for m in got if re.search(r"原則 \d+[^\d 。、）（]", m)], got


def test_範囲つきの凍結の版に欄が無ければ_記録の指紋が同じでも要確認にする(tmp_path):
    """記録は凍結の前の物。欄を消して凍結した後に同じ文を書き戻しても、凍結の版から見れば初めて書いた原則になる。"""
    root, was = recorded_with_fields(tmp_path)
    without_fields(root)
    freeze(root)
    assert impacts(root, None) == ({}, 0)   # 消したまま凍結したので、消えていることは変更に数えない
    put(root, *was)
    kinds, n = impacts(root, None)
    assert kinds == {"FN-001": "中身"} and n


def _no(row_key):
    """1 行目の row_key の欄を消した added。"""
    return lambda rows: [{k: v for k, v in rows[0].items() if k != row_key}] + rows[1:]


@pytest.mark.parametrize("broken", [
    lambda rows: 5, lambda rows: "abc", lambda rows: rows[0], lambda rows: None, lambda rows: rows + ["abc"],
    _no("origin"), _no("file"), _no("field"), _no("fingerprint"), lambda rows: [rows[0] | {"origin": ""}] + rows[1:],
    lambda rows: [rows[0] | {"origin": ["FN-001"]}] + rows[1:]],
    ids=["数", "文字", "辞書", "空", "行が文字", "origin が無い", "file が無い", "field が無い", "fingerprint が無い", "origin が空", "origin が並び"])
def test_欄の指紋の記録が崩れていたら_所を言って止め_記録を書かない(tmp_path, broken, capsys, monkeypatch):
    """人が記録を手で直して added を崩したとき。読み飛ばすと、記録した後に変えた原則が「足しただけ」に見え、
    その回の --record が変えた後の文の指紋を書くので、次の回からも要確認にならない。"""
    root, _ = recorded_with_fields(tmp_path)
    ledger = root / impact.REVIEWS
    good = impact._ledger(root)["added"]
    edit(root, FR, FLIP)
    pair = impact.run_stage(root, "設計", None, None, record=True)["pairs"][0]
    items = impact._ledger(root)["items"]
    ledger.write_text(impact.yaml.safe_dump({"items": items, "added": broken(good)}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    before = ledger.read_bytes()
    for stage in AFTER:
        for record in (False, True):
            with pytest.raises(ValueError, match=r"impact-reviews\.yaml の added"):
                impact.run_stage(root, stage, None, None, record=record)
    with pytest.raises(ValueError, match=r"impact-reviews\.yaml の added"):
        impact.confirm(root, pair["id"], "確かめた人", "直した")
    monkeypatch.setattr("sys.argv", ["impact.py", "--root", str(root), "--stage", "設計", "--record"])
    assert impact.main() == 2 and "added" in capsys.readouterr().err   # 道具として回しても、落ちずに文で止まる
    assert ledger.read_bytes() == before
    impact._write_ledger(root, items, good)   # 正しい行に戻せば、変えた原則が要確認になる
    assert impacts(root, None, "設計")[1]


@pytest.mark.parametrize("first", [0, 1])
def test_2_つの枝の記録を両方残したら_どちらの文でも要確認にする(tmp_path, first):
    """同じ欄を違う文で記録した 2 つの枝を取り込むと、同じ欄に指紋が 2 つ並ぶ。どちらの文で設計したかが分からないので、確かめ直す。"""
    root, was = recorded_with_fields(tmp_path)
    ledger = root / impact.REVIEWS
    mine = impact._ledger(root)["added"]
    edit(root, FR, FLIP)
    ledger.write_text("items: []\n", encoding="utf-8")
    impact.run_stage(root, "設計", None, None, record=True)
    other = impact._ledger(root)["added"]
    assert mine != other
    both = [mine, other][first] + [x for x in [other, mine][first] if x["field"] == "principles"]
    for fr in ((root / FR).read_text(encoding="utf-8"), was[0]):
        (root / FR).write_text(fr, encoding="utf-8")
        impact._write_ledger(root, [], both)
        assert impacts(root, None)[0] == {"FN-001": "中身"} and impacts(root, None)[1]
        for stage in AFTER:
            for pair in impact.run_stage(root, stage, None, None, record=True)["pairs"]:
                impact.confirm(root, pair["id"], "確かめた人", "直した")
        assert all(impacts(root, None, stage)[1] == 0 for stage in AFTER)   # 確かめたら戻らない
    impact._write_ledger(root, [], mine + mine)   # 同じ指紋が 2 つなら、1 つと同じ
    assert impacts(root, None) == ({"FN-001": impact.ADDED}, 0)


# ---------------------------------------------------------------- 確かめるシナリオの単体テストの出し方
@pytest.mark.parametrize("field, want", [
    ("name: 数量 0 の注文は受け付けない, ", "UT-001 数量 0 の注文は受け付けない（単体テスト）"),
    ("name: TBD, ", "UT-001（単体テスト）"),
    ("", "UT-001（単体テスト）")], ids=["題あり", "題が未定", "題なし"])
def test_確かめるシナリオの単体テストは_番号を残して題を足す(tmp_path, field, want):
    """番号は、単体テスト仕様書の行を引く手がかり。題を書いても番号は消さない。"""
    root = project(tmp_path)
    edit(root, "specs/unit/main/order.yaml", ("{id: UT-001, ", "{id: UT-001, " + field))
    assert row(root, "FN-001")["principles"][1]["tests"][-1] == want
