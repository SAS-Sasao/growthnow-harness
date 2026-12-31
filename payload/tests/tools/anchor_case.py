"""機能要件（守る原則つき）の試験に使う、架空の販売管理の原本。業務「受注」の 3 機能と、範囲の外の「医療機関マスタ」を持つ。

- 受注登録（FN-001）: 業務要件が 2 つ。手順は 1 つで、手順が指す業務要件が主。原則 2 つ
- 受注確定（FN-005）: システムの手順と人の承認の手順。業務要件は 1 つ
- 受注一覧（FN-006）: 業務フローの手順に出てこない。「いつ」は機能要件に書く
"""
import subprocess
import textwrap

from test_design_books import _biz_files
from test_render import make

FR = "docs/01-requirements/03-system/functional-requirements.yaml"
BR = "docs/01-requirements/02-business/business-requirements.yaml"
FN = "docs/02-design/01-functions/functions.yaml"
INQ = "docs/01-requirements/shared/inquiries.yaml"
DEC = "docs/00-project/decisions.yaml"
FEATURE = "specs/features/main/order.feature"

BUSINESS = """
    processes:
      - id: BP-01
        name: 受注
        description: 医療機関の注文を受注として登録し確定する
        phases: [{id: PH-01, name: 受注受付}, {id: PH-02, name: 受注確認}]
        flow:
          - {id: BP-01-S01, phase: PH-01, kind: start, actor: SH-08, step: 医療機関が注文する}
          - {id: BP-01-S02, kind: decision, actor: SH-08, step: どの経路で注文するか, label: 注文の経路,
             branch: [{when: 電話, to: S03}, {when: Web, to: S04}]}
          - {id: BP-01-S03, kind: task, actor: SH-01, means: screen, fn: [FN-001], ref: BR-001, step: 電話の注文を登録する, label: 電話の注文を登録, next: S05}
          - {id: BP-01-S04, kind: task, actor: SH-08, means: screen, step: 医療機関が Web で注文する, label: Web で注文を出す, next: S05}
          - {id: BP-01-S05, phase: PH-02, kind: decision, actor: AR-01, means: auto, step: 与信の限度を超えるか, label: 与信の限度を超えるか,
             branch: [{when: 超えない, to: S06}, {when: 超える, to: S07}]}
          - {id: BP-01-S06, kind: system, actor: AR-01, means: auto, fn: [FN-005], ref: BR-002, step: システムが受注を確定する, label: 受注を確定する, next: S08}
          - {id: BP-01-S07, kind: task, actor: SH-02, means: screen, fn: [FN-005], ref: BR-002, step: 課長が超過を承認する, label: 与信の超過を承認する, next: S06}
          - {id: BP-01-S08, kind: end}
      - {id: BP-07, name: マスタ管理}
    items:
      - id: BR-001
        title: 注文を受注にする
        process: BP-01
        purpose: 入力の誤りによる誤出荷を減らす
        volume: {count: 1 日 300 件, when: 山は 9〜11 時。利用時間は平日 7 時〜22 時}
        kpi: [{name: 誤出荷の件数（いまは月 30 件）, target: 月 5 件以下}]
      - id: BR-002
        title: 与信の範囲で確定する
        process: BP-01
        purpose: 回収できない売掛を増やさない
        kpi: [{name: 与信の超過, target: TBD}]
      - {id: BR-007, title: 医療機関を登録する, process: BP-07}
"""

PEOPLE = """
    items:
      - {id: SH-01, role: 営業事務, location: [本社（13 名）, 営業所（6 か所）]}
      - {id: SH-02, role: 経理の課長}
      - {id: SH-08, role: 医療機関の担当者}
"""

FUNCTIONAL = """
    items:
      - id: FN-001
        name: 受注登録
        kind: 機能
        br: [BR-001, BR-002]
        roles: [営業事務]
        description: 電話の注文を登録する
        rules: [単価は契約の単価を当てる。手で書き換えない, 与信の限度との比べを通す]
        exceptions: [与信の限度を超えたら保留にする]
        when: [出荷指示を送る前に、変更の連絡を受けたとき]
        principles:
          - number: 1
            text: 単価は登録のときにシステムが当てる。営業事務は単価を書き換えない。
            basis: [{name: 契約の単価の承認, inquiry: [INQ-001], decided_by: [DC-001]}]
            status: 採用
          - number: 2
            text: 同じ注文を 2 件にしない。
            basis: [{name: 二重の登録, inquiry: [INQ-002]}]
            status: 採用
      - {id: FN-005, name: 受注確定, kind: 機能, br: [BR-002], roles: [経理の課長], description: 与信の内なら確定する}
      - {id: FN-006, name: 受注一覧, kind: 機能, br: [BR-001], roles: [営業事務], description: 受注を探す, when: [医療機関から問合せを受けたとき]}
      - {id: FN-004, name: 医療機関登録, kind: 機能, br: [BR-007], description: 医療機関を登録する}
    screens:
      - {id: SC-03, name: 受注登録, type: 登録・更新, users: [SH-01], functions: [FN-001, FN-005], bp: [BP-01]}
      - {id: SC-04, name: 医療機関マスタ, type: 登録・更新, functions: [FN-004], bp: [BP-07]}
      - {id: SC-06, name: 受注一覧, type: 検索と一覧, users: [SH-01], functions: [FN-006], bp: [BP-01]}
"""

FUNCTIONS = """
    meta: {title: 機能一覧, renders_to: [{doc: DOC-D11, part: "1"}]}
    items:
      - id: FN-001
        name: 受注登録
        input: [医療機関, 数量]
        output: [受注番号]
        process: [与信の残りと比べる（RL-01）, 受注を作る]
        screens: [SC-03]
        apis: [API-001]
        rules: [RL-01]
        principle_checks:
          - {principle: 1, scenarios: [契約の単価を当てる], gap: 書き換えられないことを見るテストは無い}
          - {principle: 2, scenarios: [同じ注文を 2 回送っても 1 件になる], units: [UT-001]}
      - {id: FN-005, name: 受注確定, input: [受注番号], output: [状態], process: [確定する], screens: [SC-03]}
      - {id: FN-006, name: 受注一覧, input: [状態], output: [受注番号], process: [探す], screens: [SC-06]}
      - {id: FN-004, name: 医療機関登録, input: [医療機関コード], output: [医療機関], process: [登録する], screens: [SC-04]}
"""

INQUIRIES = """
    items:
      - {id: INQ-001, question: 単価は誰が決めますか？, status: 反映済, blocks: [FN-001]}
      - {id: INQ-002, question: 二重の登録を防ぎますか？, status: 仮置き, blocks: [FN-001]}
"""

DECISIONS = """
    items:
      - {id: DC-001, decision: 契約の単価は営業所長が承認する, decided_on: 2027-01-08, decided_by: 分科会, basis: [INQ-001], affects: [FN-001]}
      - {id: DC-002, decision: 仮置き。後から直した人に知らせる, decided_on: 2027-01-08, decided_by: 開発側, basis: [INQ-002], affects: [FN-001]}
      - {id: DC-003, decision: 受付の番号で見分ける, decided_on: 2027-01-08, decided_by: 開発側, basis: [], affects: [FN-001]}
"""

SCENARIOS = """
    # language: ja
    @FN-001
    機能: 受注登録

      シナリオ: 契約の単価を当てる
        前提 契約の単価がある
        もし 受注を登録する
        ならば 契約の単価が当たる

      シナリオアウトライン: 同じ注文を <回> 回送っても 1 件になる
        もし 同じ注文を <回> 回送る
        ならば 受注は 1 件になる

        例:
          | 回 |
          | 2 |

      シナリオ: 同じ注文を 2 回送っても 1 件になる
        もし 同じ注文を送り直す
        ならば 受注は 1 件になる
"""


def files() -> dict[str, str]:
    out = dict(_biz_files())
    out.update({BR: BUSINESS, FR: FUNCTIONAL, FN: FUNCTIONS, INQ: INQUIRIES, DEC: DECISIONS, FEATURE: SCENARIOS,
                "docs/01-requirements/02-business/stakeholders.yaml": PEOPLE})
    return out


def project(tmp, change: dict[str, list[tuple[str, str]]] | None = None, businesses="[受注]"):
    """原本を置く。change は {ファイル: [(元の字, 替える字)]}。businesses は範囲の設定（None なら設定を書かない）。"""
    fs = {k: textwrap.dedent(v).lstrip("\n") for k, v in files().items()}
    for rel, pairs in (change or {}).items():
        for a, b in pairs:
            assert a in fs[rel], (rel, a)
            fs[rel] = fs[rel].replace(a, b)
    tmp.mkdir(parents=True, exist_ok=True)
    root = make(tmp, fs)
    setting(root, businesses)
    return root


def setting(root, businesses):
    more = "" if businesses is None else f", anchor_businesses: {businesses}"
    (root / "project.yaml").write_text(f"project: {{name: 試しの案件, business: main{more}}}\n", encoding="utf-8")


def edit(root, rel, *pairs):
    p = root / rel
    t = p.read_text(encoding="utf-8")
    for a, b in pairs:
        assert a in t, (rel, a)
        t = t.replace(a, b)
    p.write_text(t, encoding="utf-8")


def git(root, *args):
    p = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def freeze(root, tag="spec/v1"):
    """今の原本を commit し、凍結の版のタグを打つ。"""
    if not (root / ".git").exists():
        git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", tag)
    git(root, "tag", "-a", tag, "-m", tag)
    return tag
