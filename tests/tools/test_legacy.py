"""現行の引き継ぎの原本の検査（tools/legacy.py の LG1・LG2）。"""
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import spec_check  # noqa: E402


def codes(tmp: pathlib.Path, files: dict[str, str]) -> list[tuple[str, str]]:
    (tmp / "project.yaml").write_text("project: {project_type: migration, business: main}\n", encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    rep = spec_check.run(tmp, None, False)
    return [(i["code"], i["msg"]) for i in rep.items if i["code"].startswith("LG")]


ASSETS = "docs/01-requirements/00-input/legacy-assets.yaml"


def test_業務の名前も_unknown_も無い行は_LG1(tmp_path):
    got = codes(tmp_path, {ASSETS: "items:\n  - {id: LA-001, name: ORD001, business: 受注登録}\n  - {id: LA-002, name: ORD002, business: unknown}\n"
                                   "  - {id: LA-003, name: OLDRPT, business: ''}\n  - {id: LA-004, name: GONE, status: 削除}\n"})
    assert [c for c, _ in got] == ["LG1"] and "LA-003" in got[0][1]


def test_ソースの本文の形は_LG2_業務の文は通る(tmp_path):
    got = codes(tmp_path, {ASSETS: """items:
  - {id: LA-001, name: ORD001, business: 受注登録, note: "金額が 10 万円以上なら 1000 円を引く", calls: [ORD002], file: cbl/ORD001.cbl}
  - {id: LA-002, name: ORD002, business: 在庫引当, note: "SUBTRACT LK-QTY FROM STK-ON-HAND"}
survey:
  - {item: 処理, content: "//STEP010  EXEC PGM=ORD001"}
"""})
    assert [c for c, _ in got] == ["LG2", "LG2"]
    assert "LA-002" in got[0][1] and "survey" in got[1][1]


def test_原本が無ければ何も出ない(tmp_path):
    assert codes(tmp_path, {}) == []


SPEC = "docs/01-requirements/00-input/legacy-spec.yaml"
THREE = """items:
  - {id: LA-001, name: ORD001, type: プログラム, lines: 33, business: 受注登録, decision: 移す}
  - {id: LA-002, name: ORD002, type: プログラム, lines: 17, business: 在庫引当, decision: 移す}
  - {id: LA-003, name: OLDRPT, type: プログラム, lines: 7, business: unknown, decision: 移さない, reason_type: 廃止, reason: 使わない帳票}
  - {id: LA-004, name: ORDREC, type: コピー句, lines: 5, business: 受注登録}
  - {id: LA-005, name: TAXCALC, type: プログラム, lines: 0, missing: true, business: unknown}
"""


def test_根拠の誤りは_LG3(tmp_path):
    got = codes(tmp_path, {ASSETS: THREE, SPEC: """items:
  - {id: LS-001, business: 受注登録, statement: 値引く, evidence: [{asset: LA-001, lines: "27-29"}], confidence: 根拠あり}
  - {id: LS-002, business: 受注登録, statement: 根拠の無い文, confidence: 根拠あり}
  - {id: LS-003, business: 受注登録, statement: 一覧に無い, evidence: [{asset: LA-099, lines: "1"}]}
  - {id: LS-004, business: 受注登録, statement: 行の外, evidence: [{asset: LA-001, lines: "30-99"}]}
  - {id: LS-005, business: 受注登録, statement: 問合せが無い, confidence: 根拠なし}
  - {id: LS-006, business: 受注登録, statement: 問合せに回した, confidence: 根拠なし, inquiry: C-LA-01}
dictionary:
  - {item: 数量, evidence: [{asset: LA-002, lines: "1"}]}
"""})
    lg3 = [m for c, m in got if c == "LG3"]
    assert [m.split(":")[0] for m in lg3] == ["LS-002", "LS-003", "LS-004", "LS-005"]
    assert not [c for c, _ in got if c == "LG4"]   # LA-001・LA-002 は根拠に引かれ、LA-003 は移さない、コピー句と足りない資産は対象外


def test_根拠の範囲が広すぎれば_LG3_分けて引いても合わせて数える(tmp_path):
    got = codes(tmp_path, {ASSETS: THREE, SPEC: """items:
  - {id: LS-001, statement: 全体, evidence: [{asset: LA-001, lines: '1-33'}]}
  - {id: LS-002, statement: 分けて全体, evidence: [{asset: LA-001, lines: '1-10'}, {asset: LA-001, lines: '11-20'}]}
  - {id: LS-003, statement: 狭い, evidence: [{asset: LA-001, lines: '27-29'}]}
  - {id: LS-004, statement: 短いファイルは全部でよい, evidence: [{asset: LA-004, lines: '1-5'}, {asset: LA-002, lines: '1-8'}]}
"""})
    wide = [m for c, m in got if c == "LG3"]
    assert [m.split(":")[0] for m in wide] == ["LS-001", "LS-002"] and "33 行のうち 33 行" in wide[0]


def test_根拠の範囲の目安は案件の初期値の表が勝つ(tmp_path):
    got = codes(tmp_path, {ASSETS: THREE, "templates/standards/tailoring-defaults.yaml": "legacy_evidence: {max_lines: 2}\n",
                           SPEC: "items:\n  - {id: LS-001, statement: 3 行, evidence: [{asset: LA-001, lines: '27-29'}]}\n"})
    assert [c for c, _ in got if c == "LG3"] == ["LG3"]


def test_対象の資産に行も理由も無ければ_LG4_理由があれば出ない(tmp_path):
    spec = "items:\n  - {id: LS-001, statement: 値引く, evidence: [{asset: LA-001, lines: '27'}]}\n"
    (tmp_path / "a").mkdir()
    got = codes(tmp_path / "a", {ASSETS: THREE, SPEC: spec})
    assert [c for c, _ in got] == ["LG4"] and "LA-002" in got[0][1]
    (tmp_path / "b").mkdir()
    assert codes(tmp_path / "b", {ASSETS: THREE, SPEC: spec + "not_restored:\n  - {asset: LA-002, reason_type: 次の回, reason: 次の業務で復元する}\n"}) == []
    (tmp_path / "c").mkdir()
    assert codes(tmp_path / "c", {ASSETS: THREE}) == []   # 仕様書を書く前は LG4 を出さない
    for i, only in enumerate(("dictionary:\n  - {item: 数量, evidence: [{asset: LA-001, lines: '27'}]}\n",
                              "behaviors:\n  - {kind: 帳票, name: 受注の一覧, evidence: [{asset: LA-001, lines: '27'}]}\n",
                              "not_restored:\n  - {asset: LA-001, reason_type: 次の回, reason: 次の業務で復元する}\n")):
        (tmp_path / f"d{i}").mkdir()
        got = codes(tmp_path / f"d{i}", {ASSETS: THREE, SPEC: only})   # 業務ルールの行が無くても出す
        assert [c for c, _ in got] == ["LG4"] and "LA-002" in got[0][1]


def test_秘密らしい文字列は_LG5_で止め_値は出さない(tmp_path):
    bad = ["password=Passw0rd", "PWD: s3cr3t!", "パスワード：Abcd1234", "jdbc:oracle:thin:@db01:1521:orcl",
           "postgresql://app:pw123@db/orders", "Server=db01;Database=x;User Id=sa;", "sqlplus scott/tiger@orcl",
           "パスワードは Tiger123", "初期のパスワードは「abc12345」", "password を Admin2024! にする", "パスワードの初期値：Qwerty99"]
    ok = ["パスワードは 8 文字以上にする", "パスワードは SHA-256 で保存する", "パスワード: 必須", "接続先は受注の DB サーバー",
          "https://example.com/help を開く", "パスワードは8文字以上、英数字を混ぜる", "パスワードの変更は SC-001 で行う",
          "パスワードの確認は ORD001 が行う", "パスワードは bcrypt12 で保存する", "パスワードの有効期限は 90 日"]
    body = "items:\n" + "".join(f"  - {{id: LA-{n:03d}, business: x, note: '{v}'}}\n" for n, v in enumerate(bad + ok, 1))
    body += "  - {id: LA-900, name: ORD001, business: x}\n"   # 資産の名前は値とみなさない
    got = codes(tmp_path, {ASSETS: body})
    lg5 = [m for c, m in got if c == "LG5"]
    assert [int(m.split()[0]) for m in lg5] == list(range(2, 2 + len(bad)))
    assert not any("Passw0rd" in m or "tiger" in m for m in lg5)


def test_理由は区分と文の両方が要り_次の回は分母から外さない(tmp_path):
    assets = THREE.replace("reason_type: 廃止, reason: 使わない帳票", "reason: 使わない帳票")
    spec = ("items:\n  - {id: LS-001, statement: 値引く, evidence: [{asset: LA-001, lines: '27'}]}\n"
            "not_restored:\n  - {asset: LA-002, reason: 区分が無い}\n  - {asset: LA-005, reason_type: あとで, reason: 区分が違う}\n")
    got = codes(tmp_path, {ASSETS: assets, SPEC: spec})
    msgs = [m for c, m in got if c == "LG4"]
    assert sum("reason_type" in m for m in msgs) == 3   # LA-003（移さない）と not_restored の 2 行
    assert any(m.startswith("LA-002") for m in msgs) and any(m.startswith("LA-003") for m in msgs)   # 理由が欠けると対象に残る
    import legacy
    later = {"not_restored": [{"asset": "LA-001", "reason_type": "次の回", "reason": "次に"}, {"asset": "LA-002", "reason_type": "廃止", "reason": "使わない"}]}
    assert list(legacy.excluded(later)) == ["LA-002"] and list(legacy.deferred(later)) == ["LA-001"]


def test_担当が書く名前も_LG2_で見る_道具が書く一覧の名前は見ない(tmp_path):
    got = codes(tmp_path, {SPEC: "behaviors:\n  - {kind: 帳票, name: 'SELECT * FROM ORDERS', confidence: 根拠なし, inquiry: C-LA-01}\n",
                           ASSETS: "items:\n  - {id: LA-001, name: 'PERFORM UNTIL', business: x}\n"
                                   "data:\n  - {name: 'SELECT ID FROM T'}\n"})
    lg2 = [m for c, m in got if c == "LG2"]
    assert len(lg2) == 2 and "data[1].name" in lg2[0] and "behaviors[1].name" in lg2[1]


def test_根拠を細切れに並べても合計が広ければ_LG3_で率に数えない(tmp_path):
    import legacy
    assets = "items:\n  - {id: LA-001, type: プログラム, lines: 1000, business: x}\n  - {id: LA-002, type: プログラム, lines: 1000, business: x}\n"
    many = ", ".join(f"{{asset: LA-001, lines: '{n}-{n + 38}'}}" for n in range(1, 480, 40))   # 39 行を 12 個
    spec = (f"items:\n  - {{id: LS-001, statement: 細切れ, evidence: [{many}]}}\n"
            "  - {id: LS-002, statement: 2 本に分けて 40 行超, evidence: [{asset: LA-001, lines: '1-30'}, {asset: LA-002, lines: '1-30'}]}\n"
            "  - {id: LS-003, statement: 合わせて 40 行, evidence: [{asset: LA-001, lines: '1-20'}, {asset: LA-002, lines: '1-20'}]}\n")
    got = codes(tmp_path, {ASSETS: assets, SPEC: spec})
    assert [m.split(":")[0] for c, m in got if c == "LG3"] == ["LS-001", "LS-002"]
    rows = yaml.safe_load(spec)["items"]
    by_id = {x["id"]: x for x in yaml.safe_load(assets)["items"]}
    assert [sorted(legacy.wide_evidence(x, by_id, legacy.WIDE)) for x in rows] == [["LA-001"], ["LA-001", "LA-002"], []]


def test_呼ぶ元がある資産を未使用にすると知らせる(tmp_path):
    got = codes(tmp_path, {ASSETS: "items:\n  - {id: LA-001, name: USED, type: プログラム, lines: 9, business: x, decision: 移さない, reason_type: 未使用, reason: r, called_by: [MAIN]}\n"
                                   "  - {id: LA-002, name: IDLE, type: プログラム, lines: 9, business: x, decision: 移さない, reason_type: 未使用, reason: r, called_by: []}\n"
                                   "  - {id: LA-003, name: SUB, type: プログラム, lines: 9, business: x, called_by: [MAIN]}\n"
                                   "  - {id: LA-004, name: GONE, type: プログラム, lines: 9, business: x, decision: 移さない, reason_type: 廃止, reason: r, called_by: [MAIN]}\n",
                           SPEC: "not_restored:\n  - {asset: LA-003, reason_type: 未使用, reason: r}\n"})
    msgs = [m for c, m in got if c == "LG4"]
    assert [m.split("（")[0] for m in msgs] == ["LA-001", "LA-003"] and "呼ぶ元がある（MAIN）" in msgs[0]
