"""変更の要求（docs/00-project/changes/CR-NNN.yaml）の試験に使う、架空の販売管理の案件と変更 1 件。

案件は anchor_case（受注の 3 機能）に、受注のデータ・商品のマスタ・画面の詳細・帳票・連携・決まった時刻の処理を足したもの。
変更 1 件は「確定した受注の商品名を、後でマスタを直しても変えない」。
"""
import textwrap

import yaml
from anchor_case import FR, freeze, git, project

LEDGER = "docs/00-project/changes.yaml"
CR = "docs/00-project/changes/CR-001.yaml"
OLD = "与信の限度との比べを通す"
NEW = "与信の限度との比べを通す。確定した受注の商品名は、受注に残した値を出す"
ADDED = "受注が確定した時点の商品名を受注に残す"

DESIGN = {
    "specs/design/main/entities/EN-001.yaml": """
        id: EN-001
        name: 受注明細
        table: order_detail
        kind: トランザクション
        attributes:
          - {name: 受注番号, column: order_no, type: string(12), pk: true}
          - {name: 商品, column: product_code, type: string(20), fk: EN-002.product_code}
          - {name: 単価, column: unit_price, type: "decimal(12,2)", snapshot: 受注の日の単価を残す（後で単価が変わっても受注の金額は変えない）}
        """,
    "specs/design/main/entities/EN-002.yaml": """
        id: EN-002
        name: 商品
        table: product
        kind: マスタ
        attributes:
          - {name: 商品コード, column: product_code, type: string(20), pk: true}
          - {name: 商品名, column: product_name, type: string(100)}
          - {name: メーカー名, column: maker_name, type: string(100)}
        """,
    "docs/02-design/02-screens/screens.yaml": """
        items:
          - {id: SC-03, name: 受注登録, fn: [FN-001, FN-005]}
          - {id: SC-06, name: 受注一覧, fn: [FN-006]}
          - {id: SC-07, name: 注文履歴, fn: [FN-006]}
        """,
    "specs/design/main/screens/SC-03.yaml": """
        id: SC-03
        fields: [{name: 受注番号, io: 表示, maps_to: 受注明細.受注番号}, {name: 商品名, io: 表示, maps_to: 商品.商品名}]
        """,
    "specs/design/main/screens/SC-07.yaml": """
        id: SC-07
        list: {fields: [{name: 受注番号, maps_to: 受注明細.受注番号}, {name: 商品名, maps_to: 商品.商品名}]}
        """,
    "docs/02-design/02-screens/reports.yaml": """
        items:
          - {id: RP-01, name: 受注の一覧表, fn: [FN-006], fields: [{name: 受注番号, maps_to: 受注明細.受注番号}, {name: 商品, maps_to: 受注明細.商品, format: コードと商品名}]}
        """,
    "docs/02-design/03-interfaces/interfaces.yaml": """
        items:
          - {id: IF-01, name: 倉庫への出荷指示, direction: 送る, fn: [FN-006], fields: [{name: ORDER_NO, to: 受注明細.受注番号}, {name: ITEM_NAME, to: 商品.商品名}]}
        """,
    "docs/02-design/01-functions/batches.yaml": """
        items:
          - {id: BT-01, name: 受注の締め, fn: [FN-005]}
        """,
}

ROW = {"id": "CR-001", "raised_on": "2027-01-05", "requested_by": "営業事務", "title": "確定した受注の商品名を残す",
       "content": "受注に、確定した時点の商品名を残す", "reason": "商品名をマスタで直すと、前の受注の表示まで変わる", "kind": "変更",
       "priority": "高", "baseline": "設計の第 1 版（2026-12-25 承認）",
       "impact": {"requirements": [], "documents": [], "effort_days": 7, "schedule_effect": "無", "schedule": "", "cost_effect": "無",
                  "cost_amount": "", "cost": "", "quality": "受注の試験をやり直す"},
       "decision": "", "decided_by": "", "decided_on": "", "meeting": "", "approved_vendor_by": "", "approved_vendor_on": "",
       "approved_client_by": "", "approved_client_on": "", "contract": "範囲内", "contract_change": "不要", "contract_signed_on": "",
       "fixed_version": "", "source": "問合せ INQ-001"}

BODY = {
    "id": "CR-001",
    "base": "",
    "changes": [{"at": "FN-005", "field": "rules", "after": ADDED},
                {"at": "FN-001", "field": "rules", "before": OLD, "after": NEW}],
    "master_values": [{"at": "EN-001", "fk": "商品", "keep": ["商品名"], "when": "受注が確定した時点", "reason": "過去の受注を当時の名前で確かめるため"},
                      {"at": "EN-001", "fk": "商品", "live": ["メーカー名"], "reason": "探すときにだけ使うため"}],
    "principles": [{"at": "FN-001", "number": 1, "effect": "守る", "how": "単価の残し方は変えない"}],
    "acceptance": [{"for": ["FN-005", "FN-006"], "given": "商品「A」の受注が確定している", "when": "商品のマスタで名前を「B」に変える",
                    "then": "確定した受注は「A」のまま出る"}],
    "questions": [{"ask": "移行する過去の受注には、どの名前を入れるか", "propose": "取り出す時点のマスタの名前を入れる", "stops": "移行の対応表"}],
    "unchanged": [{"at": ["SC-03"], "reason": "確定する前の画面なので、今のマスタの値を出す"}],
}


def dump(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")


def read(root, rel):
    return yaml.safe_load((root / rel).read_text(encoding="utf-8"))


def case(tmp, body=None, row=None, ledger=True, file=True):
    """凍結の第 1 版を main に置き、その後の作業の枝に、台帳の 1 行と変更のファイルを足した案件。"""
    root = project(tmp)
    for rel, text in DESIGN.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    freeze(root)
    to_main(root)
    if ledger:
        dump(root, LEDGER, {"meta": {"title": "変更管理台帳"}, "items": [{**ROW, **(row or {})}]})
    if file:
        dump(root, CR, BODY | {"base": git(root, "rev-parse", "--short", "HEAD")} | (body or {}))
    return root


def to_main(root):
    """今の commit を main（遠隔の写し）の先端にする。"""
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


def commit(root, msg="作業", main=False):
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", msg)
    if main:
        to_main(root)


def reflect(root, only=None):
    """変更のファイルの後の文を、要件の原本へ移す（担当が手で行うこと）。"""
    doc = read(root, FR)
    rows = {r["id"]: r for r in doc["items"]}
    if only in (None, 1):
        rows["FN-005"]["rules"] = [*(rows["FN-005"].get("rules") or []), ADDED]
    if only in (None, 2):
        r = rows["FN-001"]["rules"]
        r[r.index(OLD)] = NEW
    dump(root, FR, doc)


def fixed(root, version="spec/v2", rid="CR-001"):
    """台帳に、反映した版を書く。"""
    doc = read(root, LEDGER)
    next(r for r in doc["items"] if r["id"] == rid)["fixed_version"] = version
    dump(root, LEDGER, doc)


def approved(root, main=True):
    import change_file as CF
    CF.approve(root, "CR-001", "受託側", "開発側の PM", "2027-01-08")
    CF.approve(root, "CR-001", "発注元", "発注元の PM", "2027-01-09")
    commit(root, "承認の記録", main=main)
