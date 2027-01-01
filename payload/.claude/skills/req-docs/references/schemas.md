# 要件定義書一式の YAML の形

例は架空の販売管理（受注・与信）のもの。形を示すだけで、この案件の要件ではない。

**書く・直す前に、成果物の種類ごとの決まりを、元になる文書の番号で引いて当てる**（出た行だけを読む。例の番号は `DOC-R01`）: `grep -e 全種類 -e {文書の番号} .claude/skills/customer-docs/references/deliverable-types.md`

置き場所は `docs/01-requirements/` の下の工程ごとのディレクトリ（下の表。`docs/documents.yaml` の `layout` が原本）。1 ファイル 1 文書。
どのファイルも先頭に `meta`（どの文書の元か）を置き、`items:` の下に 1 行 1 件で並べ、各行に `id` を持たせる。
ID は他の文書から外部キーとして引かれるので、**一度付けた ID は変えない・使い回さない**（消すときは `status: 削除` にする）。生きている行が削除にした行を指したまま（例: アーキテクチャの `fn`・見積の `fn`）だと spec_check が Y4 で警告する（履歴の項目 `replaced_by`・`affects`・`decided_by`・`blocks` などと決定の記録は見ない）。
`tools/spec_check.py` がこの形を前提に検査する。

**原本の文は客先がそのまま読む。** 値の文（理由・対応・決めた人・版の付け方など）に社内の語を書かない。担当の定義の名前（役割名の「設計の担当」などで書く）、道具や検査の名前、ハーネス、ファイル形式の名前（YAML）、版をタグや `req/vN` で呼ぶ言い方が当たる。語の原本は `templates/standards/customer-words.yaml` で、生成した文書にあると承認の検査で止まる（N5）。

| 置き場所 | ファイル | 文書 | ID | 書く担当 | 元になる文書（meta.renders_to の既定） |
|---|---|---|---|---|---|
| `00-input/` | `rfp-items.yaml` | RFP 項目一覧 | `RFP-NNN` | req-elicitor | DOC-X03 1 |
| `00-input/` | `intake.yaml` | 入力の整理表 | `IN-NNN` | req-elicitor | DOC-X03 2 |
| `01-requests/` | `requests.yaml` | 要望一覧 | `RQ-NNN` | req-elicitor | DOC-X03 3・DOC-R01 4 |
| `01-requests/` | `scope.yaml` | スコープ定義・未決の一覧 | `Q-NN` | scope-analyst | DOC-R01 1・DOC-R02 1 |
| `02-business/` | `stakeholders.yaml` | ステークホルダー一覧・会議体 | `SH-NN` | stakeholder-analyst | DOC-R01 2（要約）・DOC-R12・DOC-R13（Excel） |
| `02-business/` | `business-requirements.yaml` | 業務要件・業務フロー | `BR-NNN`・`BP-NN` | biz-analyst | DOC-R01 3 |
| `03-system/` | `functional-requirements.yaml` | 機能要件・想定の画面 | `FN-NNN`・`SC-NN` | fr-analyst | DOC-R02 2・3 |
| `03-system/` | `nonfunctional-requirements.yaml` | 非機能要件 | `NF-NN` | nfr-analyst | DOC-R02 3 |
| `03-system/` | `architecture.yaml` | アーキテクチャ全体図・構成の案・サブシステムの定義（任意） | `AR-NN`・`SS-NN` | system-architect | DOC-R02 4（サブシステムは DOC-R02 0） |
| `03-system/` | `tech-stack.yaml` | 技術スタックの**案** | `TS-NN` | system-architect | DOC-R02 5 |
| `03-system/` | `data-model.yaml` | データモデル（概念）（主題領域・エンティティ・関連・業務 × エンティティ） | `DA-NN`・`CE-NNN` | data-architect | DOC-R04 1〜5 |
| `04-plan/` | `plan.yaml` | PJ 計画書・WBS（大日程は `schedule`、詳細は `wbs`） | WBS 番号 | pm-planner（scope-analyst は読むだけ） | DOC-P01 1・4・5、DOC-P02 1（`wbs`） |
| `04-plan/` | `risks.yaml` | 課題・リスク管理表 | `IS-NN`・`RK-NN` | risk-manager | DOC-P01 2 |
| `04-plan/` | `estimate.yaml` | 見積もり | `ES-NN` | estimator | DOC-P01 3 |
| `04-plan/` | `test-plan.yaml` | 全体テスト計画・総合テスト計画（要件ごとの観点） | 段の名前・観点は要件の ID でつなぐ | test-planner | DOC-T01 1〜5・DOC-T02 1 |
| `04-plan/` | `migration-plan.yaml` | 移行計画 | 時刻・データの名前 | migration-planner | DOC-P03 1〜5 |
| `shared/` | `inquiries.yaml` | 問合せ一覧 | `INQ-NNN` | リード（候補は全員） | DOC-P11 1・DOC-R01 6・DOC-R02 7 |
| `shared/` | `glossary.yaml` | 用語集 | `TM-NNN` | 人が確定（候補は req-elicitor） | DOC-X02 1・DOC-R01 5・DOC-R02 6 |
| `docs/00-project/` | `decisions.yaml` | 決定の記録 | `DC-NNN` | リード（人が決めたことを写す） | DOC-P14 1・DOC-R01 7 |

公的な様式（`templates/public/`）や発注元の様式（`docs/templates/`）に流し込む文書（`form` のある文書。要件定義書の標準テンプレート・PJ 計画書・WBS・課題管理簿・リスク管理簿・非機能要求グレード）は、`meta.renders_to` ではなく目録の `expects` で原本を選ぶ。原本の側で何かを書き足す必要は無い（非機能要件の `grade` だけは任意で書く）。

## meta（どの文書の元か）

```yaml
meta:
  title: 非機能要件
  renders_to:                         # docs/documents.yaml の文書 ID と章。複数の文書にまたがってよい
    - {doc: DOC-R02, part: "3"}
  used_by: [system-architect, 設計チーム]   # 次に読む担当
items:
  - ...
```

- `meta` が無い・`renders_to` が空・目録に無い文書や章を指す → spec-check の M1・M2（警告。`--release req` のときはエラー）
- 置き場所が目録と違う → M3（警告）
- `tools/render.py` が `renders_to` に従って文書の章に流し込む。人が読む形を直したいときは原本の YAML を直す

## 共通

- `source`: 出典。`{file: samples/rfp/medical-sales-rfp.md, loc: "§3.2"}` のように、元の場所を指す。会議・チャットなら `{system: Teams, ref: "...", at: "2026-12-19"}`
- 人は**記号か役割**で書く（`SH-02`・「営業」）。名前は参画者の表（`stakeholders.yaml` の `items` の `name`）にだけ書き、ほかの原本は SH の ID で指す。メールアドレス・電話番号はどこにも書かない（決まりは `.claude/rules/security.md` の「人の名前」）
- 決まっていない値は空にせず `TBD` と書き、`inquiry: INQ-NNN` か `question: Q-NN` を添える
- 人が決めて変えた行には `decided_by: [DC-NNN]` を付け、決定の記録（`docs/00-project/decisions.yaml`）を指す
- **ID を指す項目は常にリストで書く**（`inquiry: [INQ-003]`・`question: [Q-02]`・`blocks: [FN-001]`。1 つでもリスト）。`tools/inquiries.py link` と検査が同じ形で読むため
- **RFP・議事録の言葉を写すときは「」で囲む**（例: `change: RFP の「迅速に出荷する」を、15 時までの受注は当日出荷にする`）。「」の中は曖昧な言葉の検査（A2）と用語の検査（T1）の対象外になる。写しを地の文に混ぜない
- 一時のファイル（検査の結果の控え・逆引きのスクリプトなど）は `.claude/state/tmp/` に置く（Git に入らない）。`/tmp` や `out/` に置かない

### 問合せの候補（担当が書く。`shared/candidates/`）

担当は `shared/inquiries.yaml` を書かない。候補を自分のファイルに書き、番号（`INQ-NNN`）はリードが振る。

```yaml
# docs/01-requirements/shared/candidates/fr-analyst.yaml（担当ごとに 1 本。形は inquiries.yaml の items と同じ）
items:
  - id: C-FR-01                      # C-{担当の略}-NN。略は担当の定義に書いてある
    source: [RFP-007]
    kind: 粒度の不足
    question: 与信の限度を超えた受注は、保留にしますか、登録を拒否しますか？
    proposal: 保留にし、与信の担当が承認したら確定する
    blocks: [FN-002]
    stage: 要件                      # 要件（設計の入口の確かめで一覧に出す。任意の要件のタグは止める）/ 設計（設計のタグを止める）/ 見積もり
```

- 担当は自分の文書から候補を `inquiry: [C-FR-01]` と指してよい
- リードは段の終わりに `uv run python tools/inquiries.py merge`（番号を振って問合せ一覧に足し、`C-` の参照を `INQ-` に置き換え、候補のファイルを消す）→ `uv run python tools/inquiries.py link`（問合せ・未決の `blocks` と、行の `inquiry`・`question` を両方向にそろえる）の順に回す
- 検査の B1 は、両方向がそろっていない対応を警告する
- 回答の要る時期と回答する側の振り分け: `uv run python tools/inquiries.py triage`（答えがまだの問合せの初期値の案。`--apply` で書いていない行にだけ書く）。決めるのは人で、提案までに要る重大な未決は `needed_by: 提案`、開発側の中で答えられるものは `answer_by: 内部` に直す。内部の問合せは客先向けの成果物（P11・R01・R02 などの HTML・Excel・PowerPoint）に出さない。社内用の別ファイル `_DOC-P11_内部問合せ一覧.xlsx`（名前が `_` で始まるので Pages に出ない。客先に渡さない）に出る。取込（`tools/intake.py`）はどちらのファイルの回答も読む。客先向けの生成物では、他の文書から引いた内部の問合せの ID は、前後の語ごと落とす（文の中の名詞なら「開発側の確認事項」と書く）。客先向けの生成物や Pages に内部の行か ID が出ていると `spec_check.py` の Q5 がエラーにする（手で直した成果物や古い生成物を含む）。内部の問合せにだけある語が出ていれば警告（Q5.語）。大きく言い換えた文と画像の中の文は拾えない

## phases.yaml（フェーズ完了台帳 DOC-P16。`docs/00-project/`）

`tools/phase_close.py init` が大日程（`plan.yaml` の `master_schedule.phases` の `id`・`name`・`gate`）から作る。`check PH-n [--pr N] --apply` がフェーズゲートの記録・PR・未回答の問合せ・残る課題・WBS の作業を確かめて書き、すべて満たせば状態を承認待ちにする。数える問合せは、そのフェーズまでに答えが要るもの（`needed_by` が先。無ければ段が要件・見積もりは要件定義、ほかは設計。フェーズはゲートの種類、無ければ大日程の並びで当てる）。承認は人が行い、`approve PH-n --by 会議体` で記録する（承認で基準を取る。AI の判断で打たない）。`approve` は条件を承認の時点の原本で確かめ直す。基準の commit は squash のマージ後も残るように main にあるもの（HEAD と main の分かれ目）を書くので、成果物の PR をマージして main を取り込んでから打つ。

```yaml
meta: {title: フェーズ完了台帳, renders_to: [{doc: DOC-P16, part: "1"}, {doc: DOC-P16, part: "2"}]}
phases:
  - id: PH-2                 # 大日程のフェーズの ID
    name: 要件定義
    status: 実施中           # 未着手 / 実施中 / 承認待ち / 承認済
    gate: req/v1             # フェーズゲート（無ければ空）
    plan_start: "2027-03"    # 大日程の写し（check が更新する。承認の後は基準として変えない）
    plan_end: "2027-05"
    actual_start: ""         # WBS の作業の実績から
    actual_end: ""
    approver: ""             # 承認する会議体（人が書く）
    approved_by: ""          # approve が書く
    approved_on: ""
    pr: ""
    open_inquiries: ""       # check が書く数
    open_issues: ""
    baseline_on: ""          # 基準を取った日（approve が書く）
    baseline_commit: ""
    report: ""               # フェーズ完了の報告へのリンク（人が書く）
conditions:
  - id: PH-2-C1              # 行は複数行で書く（道具が値を書き換えるため）
    phase: PH-2
    check: ゲートの記録
    text: フェーズゲートを通した記録がある
    result: 未確認
    evidence: ""
  # check は ゲートの記録 / PR / 問合せ / 課題 / WBS / 取り決め（要件定義のフェーズだけ）。書かない行は人が確かめて result を書く
  # result は 満たす / 満たさない / 未確認 / 対象外
reports:                     # 任意。フェーズ完了の報告（report PH-n が作る。作ったフェーズだけ、台帳の Excel に 1 枚足される）
  - id: PH-2
    written_on: "2027-05-31" # 数えた日（道具が書く。conditions から carried までも道具が数えて書き、数えられない物は 未確認）
    asks:                    # 決めてほしいこと（人が書く）
      - {ask: 残る問合せを設計へ持ち越して、要件定義を終えるか, proposal: 終える, otherwise: 設計の始まりが遅れる, due: "2027-06-04"}
    conditions:
      - {check: 問合せ, text: 未回答の問合せが無い, result: 満たさない, left: 1 件, evidence: 下の「持ち越し 1」}
    schedule:                # note（理由）だけ人が書く
      - {item: 要件の承認, plan: "2027-05-28", actual: "2027-05-28", late: 0, note: ""}
    documents:
      - {doc: DOC-R01, name: 業務要件定義書, version: v1, total: 14, open: 0, approved_on: "2027-05-26"}
    carried:                 # text（短い言い方）と otherwise（間に合わないと困ること）は人が直してよい
      - {ref: INQ-001, text: 請求書の宛名をどちらにするか, owner: 発注元, due: "2027-06-11", otherwise: 請求書の設計が始められない}
    lessons:                 # 次に生かすこと（人が書く）
      - {what: 例外の決まりの指摘が多く出た, cause: 例外を聞く順が決まっていなかった, fix: 確かめる表に例外の欄を足す, start: 設計の始めから}
    vendor_by: ""            # 受託側の承認（approve --side 受託側 が書く）
    vendor_on: ""
```

**フェーズ完了の報告**: 仮置きの問合せ（発注元の回答を待つ物）は回答済みに数えず、「仮置き N 件」と分けて出す（報告を作ったフェーズの台帳の条件も同じ）。`phase_close.py report PH-n` が、発注元に見せる 1 枚の中身を `reports` に書く。もう一度打つと数だけが新しくなり、人が書いた欄は残る。まとめの文は、条件の結果と `asks` から作る。受託側の承認は `approve PH-n --side 受託側 --by 人`、発注元の承認は今までの `approve PH-n --by 会議体` で記録する（どちらも人の承認の記録として打つ）。承認した後は書き直さない。区切りの実績は、`plan.yaml` の `milestones` の行に任意の `actual`（終わった日）を書くと出る。無ければ「未確認」になる。社内の値（単金・利益率・工数など）と作り方の語がどこかにあれば、シートを作らずに知らせる。

フェーズで終えたレビューの指摘は `tools/phase_close.py lessons PH-n` で一覧にし、Skill `feedback-intake` に 1 件ずつ渡す（台帳は書き換えない）。

計画の見直しを始めた案件（`plan-reviews.yaml` がある案件）だけ、条件が 3 つ増える。途中から始めたときは、`init` が承認の前のフェーズに足す。

| check | 満たすとき |
|---|---|
| 成果物 | このフェーズの成果物のレビュー指摘表が、完了の条件を満たす |
| 予定と実績 | 承認した計画からの遅れが見直しの線を越えていないか、越えた分を見直しに起こしてある。承認した計画の作業か区切りが今の計画に 1 件でも見つからなければ「未確認」。遅れて終わったフェーズは、そのフェーズでだけ数える |
| 計画の見直し | このフェーズの終わりの見直しの記録がある。新しい版の案を出してあるか、変えないと PM が確かめてある |

## plan-reviews.yaml（計画の見直し DOC-P21。`docs/00-project/`）

承認した計画と、見直した計画の差・理由・ほかの案・承認を残す。新規の PJ と追加開発で同じ入口を使う（追加開発は変更の番号を `changes` に入れる）。道具は `tools/plan_review.py`。

| すること | 打つ物 |
|---|---|
| 始める | `init` → `propose --trigger 契約 --reason 始めの計画`（第 1 版の写しを取る） |
| 見直しが要るかを見る | `check`（`--today YYYY-MM-DD` で日を変えられる） |
| 新しい版の案を起こす | 計画と見積の原本を直してから `propose --trigger フェーズの終わり --ref PH-2 --reason "…"`。追加開発は `--trigger 変更 --change CR-002` |
| 変えないと残す | 同じ形に `--keep` を付ける。版は上げず、受託側の PM の確認だけを取る |
| 案を直した後に写しを取り直す | `propose --id 2`（承認の前だけ） |
| 断られた案・片方が承認した後に変える案を取り下げる | `withdraw 2 --by 人か会議体 --on YYYY-MM-DD --reason "…"` → 新しい案を `propose` で起こす。前の承認は記録に残り、新しい案に引き継がない（人が書いた理由・ほかの案・決めてほしいことは引き継ぐ）。版の番号は使い回さない |
| わざと減らした作業を遅れの数え方から外す | `drop --work 印 --by 人か会議体 --on YYYY-MM-DD --change CR-002`（番号が無ければ `--reason "…"`）。印は `check` に出る。人が決めた後に打つ |
| 人の承認を記録する | `approve 2 --side 受託側 --by 人か会議体 --on YYYY-MM-DD`、`--side 発注元` も同じ。変更契約は `sign 2 --on YYYY-MM-DD` |

- **道具は金額と日付を決めず、承認を埋めない**。承認は人がし、その記録として打つ（AI の判断で打たない）
- 差は原本に書かない。版ごとの写し `plan-baselines/v{N}.yaml` から毎回出す。写しは道具が取り、手で直さず、前の版も消さない（commit の番号だけでは、浅い写しで前の版を読めないため）
- 版が基準になるのは、双方が承認し、契約の変更が要るときは変更契約を締結した後である。その日から、予定と実績はその版と比べる。始めの計画からの遅れも並べて出す
- 遅れと進み具合は、承認した計画の作業を 1 件ずつ、今の計画でどうなったかをたどって数える。同じ作業かは名前（範囲・成果物・作業）で見分けるので、段を切り直しても、作業を別のフェーズへ移しても、承認した計画のフェーズの遅れになる
  - 名前を変えた・分けた・消したためにたどれない作業は、終わったかが分からない。承認した計画の終わりの日を過ぎた物が 1 件でもあれば、フェーズ完了の「予定と実績」を満たすとせず「未確認」とし、件数を根拠に書いて PV7.小 で知らせる。同じ名前の作業が増えて、どれか決められないときも同じ。線を越えた遅れもあれば「満たさない」とし、両方を書く
  - 進み具合の比は、たどれた作業だけの比である。たどれない件数を添えて出す
  - わざと減らした作業は、変更管理台帳の番号（却下・取り下げでない物）か理由を人が書いた物だけを外す。`drop` が `dropped` に、版・作業の印・決めた人・日・変更の番号か理由（`version`・`works`・`by`・`on`・`change`・`reason`）を書く。比べる元の版が変われば使わない。外した件数は、フェーズ完了の報告に出る
- 範囲の数は、要件定義のフェーズを承認するまでは、増えたときだけ知らせる（一覧を書いている途中のため）

```yaml
meta: {title: 計画の見直し, renders_to: [{doc: DOC-P21, part: "1"}, {doc: DOC-P21, part: "2"}]}
thresholds:                  # 見直しの線。始めの値であり、広い出典は無い。案件ごとに変えてよい
  delay_business_days: 10    # 里程標かフェーズの終わりの遅れ（営業日。この日数から）
  progress_ratio: 0.8        # 今日までに終わるはずの作業の日数のうち、終わった割合（これを下回ったら）
  progress_notice: 0.9       # 知らせる線。notice_weeks の週だけ続けて下回ったら
  notice_weeks: 2            # 見直しを起こした後、この週を過ぎてまだ越えていれば、また知らせる
reviews:
  - id: "2"                  # 見直しの番号（行は複数行で書く。道具が値を書き換えるため）
    version: 2               # 計画の版。変えない見直しは空
    trigger: フェーズの終わり # 契約（第 1 版だけ）/ フェーズの終わり / 変更 / 遅れ / 範囲か体制の変化 / リスクか課題 / 制度か方針
    refs: [PH-2]             # きっかけの元の番号（フェーズ・リスク・決定など）
    changes: []              # 任意。変更管理台帳の番号（追加開発・変更）
    raised_on: "2027-05-31"
    reason: 要件を決めた結果、画面の数が前提より増えた
    result: 見直す            # 見直す / 変えない
    asks:                    # 発注元に決めてほしいこと。{費用の差} は、写しから出した額「16,729（千円）」に置き換わる
      - {ask: 増える費用を変更契約で結ぶか, proposal: "結ぶ。増える額は {費用の差}", otherwise: 設計に入れない, due: "2027-06-11"}
    notes:                   # 差の理由。part は 範囲 / 日程 / 体制。変わらない物も、行を置けば「変わらない」と出る
      - {part: 範囲, item: 画面, why: マスタの管理の画面が要ると分かった}
    alternatives:            # 選ばなかった案。cost_diff は円
      - {plan: 足した画面を稼働の後に作る, cost_diff: 0, cost_note: 後で別に見積もる, go_live: "2028-01-11", why_not: 手作業が増える}
    meeting: ステアリング会議  # 発注元が承認する会議体
    approved_vendor_by: ""   # ここから下の承認の欄は approve・sign が書く
    approved_vendor_on: ""
    approved_client_by: ""
    approved_client_on: ""
    contract_change: ""      # 要 / 不要。承認の前に人が書く
    contract_signed_on: ""
    based_on: ""             # 比べる元になった日
    copy_sha: ""             # 承認した写しの指紋（始めの承認で取る）
    withdrawn_by: ""         # 取り下げの記録は withdraw が書く
    withdrawn_on: ""
    withdrawn_reason: ""
    seen: {}                 # 起こしたときの画面・機能などの数
    work: {}                 # 起こしたときの工数の合計の指紋。道具が書く（数のままは書かない）
```

検査（`tools/plan_review.py check`。`spec_check` も同じ物を見る。この原本が無い案件では見ない）:

| 番号 | 知らせること | 重さ |
|---|---|---|
| PV1 | 記入の欠けと選べない値（始めの計画の承認・差の理由・ほかの案が無いなど） | 知らせる |
| PV2 | 承認した版の写しが無いか、承認の後に変わった。承認の欄が消えた | 止める |
| PV3 | フェーズを承認したのに、見直しの記録が無い | 止める |
| PV4 | 日程か費用の変わる変更・範囲の数の変化に、見直しの記録が無い。承認した前提と一覧の違いはここだけが言い、見積の前提の検査（K4）は言わない | 知らせる |
| PV5 | 見直しの線を越えた（遅れ・進み具合の比） | 知らせる |
| PV6 | 進み具合の比が、知らせる線を続けて下回った | 知らせる |
| PV7 | 承認した計画と金額・里程標・工数の合計のどれかが違うのに、新しい版の案が無い。承認を待つ案があるときは、案と比べて同じように止める。ほかの違いは PV7.小 で知らせる。WBS の行を分けただけなら合計は変わらず、知らせない。金額の変わらない工数の違いは、`--keep` で起こして PM が確かめれば止まらない | 止める |
| PV8 | 契約の変更が要るのに、締結の前に基準にした | 止める |
| PV9 | 計画の人数が、参画者の表か体制の表の備考と違う。道具はどちらにも合わせない | 知らせる |

## kickoff.yaml（PJ 開始前の取り決め。PJ 運営ガイドライン DOC-P19。`docs/00-project/`）

PJ 管理チーム（`/pm-team`）が PM と壁打ちで書く。`tools/kickoff.py init` が空の見本を置き、`questions` が決めていない問い（点検表 `templates/checklists/pj-kickoff.yaml`）を出し、`check` が検査する（spec_check の PK1〜PK7。原本が無い・空・読めないときも PK1 で止まる）。
**値の正は 1 か所**: 文書の置き場所は `plan.yaml` の `management.documents.place`、会議体と体制は `stakeholders.yaml`、社内の見積の前提は `estimate.yaml` の `reserves`・`pricing` に書き、ここには合意の状態（`agreements`）だけを持つ。
PJ 計画書のコミュニケーションの節に「使うツール」「議事録の承認」の表、レビュー管理の節に「客先レビューの期限」の表、開発の方針の表の先頭に「開発方式」の行（開発計画に書いた行が勝つ）、会議体一覧に会議ツール・議事録の承認の列が出る。

```yaml
meta: {title: PJ 開始前の取り決め, renders_to: [{doc: DOC-P19, part: "1"}, {doc: DOC-P19, part: "2"}, {doc: DOC-P19, part: "3"}, {doc: DOC-P19, part: "4"}, {doc: DOC-P19, part: "5"}, {doc: DOC-P19, part: "6"}]}
agreements:                  # 合意の単位ごと（点検表の groups。method・pm_tool・meeting_tool・documents・minutes・review・meetings・members・internal_estimate）
  minutes:
    status: 確認中           # 未確認 / 確認中 / 合意 / 対象外（対象外は reason が要る。中身の無い理由「なし」「不要」などは PK1）
    agreed_on: ""            # 合意した日（合意なら要る。今日より後は PK1）
    agreed_with: 発注元の PM # 合意した相手（合意なら要る。役割か名前）
    due: "2027-01-15"        # 合意の期限（未確認・確認中なら要る。過ぎた未合意は PK2）
    inquiry: INQ-012         # 問合せの番号（未合意を問合せに起こしたとき）
    reason: ""               # 対象外の理由
method:
  choice: ウォーターフォール # ウォーターフォール / アジャイル / 混在
  reason: 要件を要件定義で固め、請負で費用を最初に決めるため
  scope: ""                  # 混在のとき、アジャイルで進める範囲
  agile_checks: []           # アジャイル・混在のとき: [{no: 1〜9, result: 済, note: ""}]（IPA アジャイル開発版モデル契約の契約前チェックリスト。済の項目だけ満たすと数える。NG・未は PK5）
tools:
  pm: {name: 課題管理の共有の場, use: [課題, 宿題, 提出の連絡], owner: 開発側}   # PJ 管理ツール
  meeting: {name: オンライン会議, note: ""}                                      # 会議ツールの既定（会議ごとに違うものは stakeholders.yaml の meetings の tool）
minutes:                     # 議事録の承認フロー
  author: 開発側の PM
  within: 会議の翌営業日まで
  attach: 会議のチケットに添付する
  approver: 発注元の PM
  approve_within: 2 営業日以内
  revise_within: 指摘の翌営業日まで
  actions: 宿題は担当・期限・チケットの番号を書く
review:                      # 成果物のレビュー期限
  notify: 提出のチケット
  within: 5                  # 指摘を返す期限（正の営業日の数か期限の文。0 や負は PK1）
  overdue: 期限の翌日の定例で扱いを決める
```

## migration-runbook.yaml（移行手順書 DOC-P06。`docs/01-requirements/04-plan/`）

全種別で作る（初期データの投入・本番の切り替え・リリースの手順）。`tools/runbook_sheet.py init` が移行計画の切り替え（`cutover`）と切り戻し（`fallback`）から下書きを起こす（移行計画が無ければ手で書く）。Excel のシートは、作業のルール・タイムチャート・手順・判定の時刻と戻る期限・連絡先。「タイムチャート」と「手順」は同じ行から作る。線表は予定と実績のある日と、その次の日の升を持つ（予定より遅れた実績も線表に出る。それより後の日は原本に実績を書いて作り直すと出る）。印刷は A3 横に、予定か原本の実績のある日ごとに 1 ページ（次の日に予定が無ければ次の日の 6 時まで）。当日の実績の時刻と結果は Excel の「手順」のシートに書く。Excel は作り直すと原本から作り直すので、作り直す前に `uv run python tools/runbook_sheet.py pull --from 当日の.xlsx`（`--dry-run` で確かめてから）で原本の `actual_start`・`actual_end`・`result` に書き戻す（空の欄は原本を消さない。当日の Excel は写しを取って書く）。

```yaml
meta: {title: 移行手順書, renders_to: [{doc: DOC-P06, part: "1"}, {doc: DOC-P06, part: "2"}, {doc: DOC-P06, part: "3"}, {doc: DOC-P06, part: "4"}, {doc: DOC-P06, part: "5"}]}
step_minutes: 30             # 線表の 1 升の分（15 / 30 / 60）
rules: [判断は移行の責任者が行う, 作業の始めと終わりをチャットに書く]   # 作業のルール（連絡・判断・記録）
steps:
  - id: MS-01
    stage: 作業              # 段
    side: 共通               # 新 / 旧 / 共通
    content: 取り込みのジョブを流す（コマンド・画面まで具体的に）
    who: [SH-18]
    needs: []                # 前提の手順 ID
    plan_start: "2028-01-09 08:00"   # "YYYY-MM-DD HH:MM"
    plan_end: "2028-01-09 12:00"
    actual_start: ""
    actual_end: ""
    success: 件数の差が 0    # 成功の条件
    check: 取り込みの件数の一覧を見る   # 確かめ方（見る所）
    on_fail: MR-01           # 失敗のときの対応（切り戻しの手順 ID）
    result: ""               # 済 / 中断 / 切り戻し
    mark: ""                 # 判定の時刻 / 戻る期限 / 判定の時刻と戻る期限
rollback: []                 # 切り戻しの手順（steps と同じ欄）
contacts:
  - {who: [SH-16], role: 移行の責任者, means: 電話}
```

## intake.yaml（入力の整理表）

RFP 以外の入力（議事録・チケット・チャット・既存の資料）を、1 件 1 行に分けて種類を付ける。要望になったものは requests.yaml へ、決まったことは決定の記録へ、聞くことは問合せの候補へ回す。

```yaml
meta: {title: 入力の整理表, renders_to: [{doc: DOC-X03, part: "2"}]}
items:
  - id: IN-001
    source: {system: 議事録, ref: "docs/00-project/minutes/2026-12-19.md", at: "2026-12-19"}
    kind: 要望                       # 要望 / 課題 / 決定 / 質問 / 前提
    text: 「締めは月末だけでなく 20 日もある」   # 元の言葉は「」で写す
    who: SH-04                       # 誰の発言か（役割）
    to: [RQ-012]                     # 行き先（要望・決定・問合せの候補・未決）。行き先が無ければ reason
    reason: ""
```

## rfp-items.yaml

```yaml
items:
  - id: RFP-001
    text: 受注を画面から登録できること          # RFP の文をそのまま写す（言い換えない）
    source: {file: samples/rfp/medical-sales-rfp.md, loc: "§3.1 (1)"}
    kind: 要求          # 要求 / 制約 / 前提 / 提出物 / 評価の基準
    who: [営業事務]     # 任意。文に書かれた担当（RFP の言葉のまま）。業務フローの actor の元になる
    means: 画面         # 任意。文に書かれた手段（電話・FAX・画面・自動・紙 等）
    route:              # 行き先。どれか 1 つ以上
      to: [RQ-001]      # 要望 RQ・問合せ INQ のどちらか
      # out_of_scope: "理由"   # 対象外にするなら to の代わりに理由を書く
```

## requests.yaml

```yaml
items:
  - id: RQ-001
    text: 営業が受注を画面から登録したい
    source: [RFP-001]               # RFP 項目か、整理表の IN
    requester: 営業                 # 記号か役割
    handling: 要件にした            # 要件にした / 対象外 / 未決
    reason: ""                      # 対象外・未決のとき理由
```

## glossary.yaml

```yaml
items:
  - id: TM-001
    term: 受注                       # 仕様で使う言い方（1 つ）
    definition: 得意先から商品の注文を受けた記録。登録した時点で発生し、出荷指示を作った時点で終わる
    context: BP-01                  # どの業務での意味か
    customer_terms: [オーダー]       # 発注元の別の言い方（見つけたら term に寄せる）
    avoid: [注文]                    # 仕様に書かない言い方
    maps_to: {entity: 受注}          # 設計のエンティティ名（設計が始まったら入れる）
    examples: {"yes": "電話で受けた注文を登録したもの", "no": "見積もり"}   # yes・no は引用符で囲む（囲まないと真偽値に化ける）
    source: [RFP-001]
    status: 候補                     # 候補 / 確定（確定にするのは人）
```

## stakeholders.yaml

```yaml
meta: {title: ステークホルダーと会議体, renders_to: [{doc: DOC-R01, part: "2"}], names: fictional}   # names: fictional は架空の名前の印（公開のリポジトリだけ。実名には付けない）
items:                               # 参画者の表（同じ人はここに 1 回だけ書く。ほかの文書は SH の ID で指し、名前はここから引く）
  - id: SH-01
    role: 営業                       # PJ での役割
    name: 営業 一郎                  # 名前（開発側も発注元も。分からなければ空にし、文書には「部署・役割（名前は未確認）」と出る）
    side: 発注元                     # 所属（発注元 / 開発側 / 発注元の取引先 / 関係する外部）。体制図の左右はこれだけで決める
    period: {from: "2027-01", to: "2027-06"}   # 参加する期間（入れ替わりは行を消さず新しい行を足す）
    contact: チャット                # 連絡の手段の名前（会議ツール・課題管理簿など。メールアドレス・電話番号は書かない。あれば PK8）
    abbr: 営業                       # 任意。8 字までの略した呼び名（WBS の Excel のチーム・担当者の狭い列、画面と使う人の表の列の見出し、体制図の担当の箱の「役割と人数」の行に使う。無ければ label → role）
    dept: 営業部
    decides: []                      # 何を決めるか
    interests: [受注入力の手間]
    meetings: [週次定例]
  - id: SH-02
    role: 営業事務
    dept: 営業部
    side: 発注元
    count: 30                        # 人数のある集まり（名前は書かない。図には「部署・役割（N 人）」と出る）
    contact: 課題管理簿
  - id: SH-03
    role: 受注の承認をする営業事務
    dept: 営業部
    side: 発注元
    count: 4
    part_of: SH-02                   # 任意。この人数を含む行の ID（内数）。人数を足すときに二重に数えず、体制図の同じ箱では元の行の下に「うち」を付けて出す。内数の内数は書かない（PK7 が知らせる）
  - id: SH-16
    role: 開発側の PM
    name: 開発 花子
    side: 開発側
    dept: 開発部
    contact: 会議ツール
    decides: [計画の変更]
meetings:                            # 会議体
  - name: 週次定例
    purpose: 進み具合・問合せの確認
    frequency: 週 1 回
    attendees: [SH-01, SH-16]
    materials: 問合せ一覧・WBS        # 任意。資料（会議体一覧の Excel に出る）
    minutes: SharePoint の議事録のフォルダ   # 任意。議事録の置き場所（同上）
    tool: 対面                       # 任意。会議ツール（無ければ PJ 開始前の取り決め kickoff.yaml の tools.meeting）
```

- 参画者は名前で書く（`name`）。公開のリポジトリの案件（試しの案件など）は架空の名前にし、ファイルの先頭に `meta: {names: fictional}` を書く。印は架空の人にだけ付ける（印が無く名前があり、非公開と確かめられなければ PK6 のエラー。空の見本には入れない）。協力会社の人は所属を開発側にし、部署に会社の区分を書く。名前はステークホルダー一覧（名前・所属・部署・役割・決めること・参加する期間・連絡の手段の列）・PJ 計画書の体制・会議体一覧の出る人に出る。決めること（`decides`）のある人に名前も部署も無いと PK1、決める人・窓口に名前が無いか伏せ字（hooks H13 の `P-07` など）なら PK7 の警告、ほかの人は知らせだけ（`tools/kickoff.py`）。伏せ字は AI が戻さない。名前は PM が書く

- 業務要件定義書（DOC-R01）の 2 章には、体制図・関係図と要約の表（関係者は役割と決めること、会議体は名前・目的・頻度）だけを出す。部署・場所・人数・関心事・影響度・出る会議体・会議体の外の連絡・未決などの詳細はステークホルダー一覧（DOC-R12。Excel）、会議体の出る人・時期・ここで決めること・資料・議事録の置き場所は会議体一覧（DOC-R13。Excel）に出る（`tools/people_sheet.py`。オーナー指摘 101。2026-12-20）。原本はこのファイルのまま（Excel は生成物）。会議体の時期・ここで決めることは `plan.yaml` の `meetings` から名前で合わせる

## scope.yaml

```yaml
in_scope: [受注登録, 与信確認]
out_of_scope:
  - {item: 請求, reason: RFP §2 で別の案件とされている}
assumptions: []
constraints: []
items:                               # 未決（プレースホルダ）
  - id: Q-01
    question: 締めの時刻は何時か？    # 疑問形で書く
    blocks: [FN-003]                 # 止まるもの
    owner: 業務の担当                 # 決める人（役割）
    due: TBD
```

## inquiries.yaml（問合せ一覧）

```yaml
items:
  - id: INQ-001
    source: [RFP-007]
    kind: 粒度の不足                 # 不明確 / 粒度の不足 / 矛盾 / 抜け / 提案（共通の機能・画面の点検の抜けを案つきで聞く。tools/common_check.py）
    question: 与信の限度を超えた受注は、保留にしますか、登録を拒否しますか？
    summary: 与信の限度を超えた受注は保留にし、担当が承認したら確定する   # 任意。出典の「どこで決まったか」に出る 1 文。答えのある物は決まった中身、無い物は何を聞いているか（「〜か」）。無いと「概要なし」（spec_check B2）
    proposal: 保留にし、与信の担当が承認したら確定する
    blocks: [FN-002]                 # 答えが無いと止まる要件の ID
    stage: 設計                      # 要件（設計チームの入口の確かめ spec_check --ready design で一覧に出す。任意の要件のタグ req/vN は止める）/ 設計（設計のタグ spec/vN を止める）/ 見積もり
    needed_by: 要件定義              # 回答の要る時期: 提案 / 要件定義 / 設計（工数や要件が変わるものは要件定義まで）。tools/inquiries.py triage が初期値を出し、人が決める
    answer_by: 顧客                  # 回答する側: 内部（開発側の中で答える）/ 顧客。内部の行は客先向けの成果物に出さず、社内用の別ファイルに出る。人が決める
    due: TBD
    status: 下書き                   # 下書き / 送付済 / 回答済 / 反映済 / 仮置き
    answer: {source: "", text: "", answered_on: "", by: ""}   # by: 回答者（SH の ID か言葉）。問合せ一覧の Excel の回答日・回答者の列。客先が Excel に書いて返したものは /doc-import（tools/intake.py）が戻す
    reflected_to: []                 # 反映した要件の ID
    scope_change: false              # 任意。回答で範囲か費用が変わるなら true（tools/change_log.py draft が変更管理台帳の起票の案を出す）
    cr: ""                           # 任意。起こした変更の番号（CR-NNN。draft --apply が書く）
```

## changes.yaml（変更管理台帳。`docs/00-project/`。DOC-P18。2026-12-24）

合意した後に範囲・日程・費用を変える依頼を 1 件ずつ残す。`tools/change_log.py draft --apply` がレビュー指摘表の「要望」と、`scope_change: true` の問合せから起票の案を足す。判断は人が書く。

```yaml
meta: {title: 変更管理台帳, renders_to: [{doc: DOC-P18, part: "1"}]}
items:
  - id: CR-001
    raised_on: YYYY-MM-DD            # 起票日
    requested_by: SH-06              # 依頼元（SH の ID か言葉）
    title: 返品の受付を画面から行う     # 件名
    content: ""                      # 依頼の内容
    reason: ""                       # 変える理由
    kind: 追加                        # 追加 / 変更 / 削除
    priority: ""                     # 高 / 中 / 低
    baseline: ""                     # 基準にした版（例: 要件定義書 1.0）。影響はこの版との差で調べる
    impact:
      requirements: [FN-003]
      documents: [DOC-R01]
      effort_days: 3                 # 工数（社内だけ。客先と共有する台帳には出さない）
      schedule_effect: ""            # 有 / 無
      schedule: 結合テストが 1 週遅れる
      cost_effect: ""                # 有 / 無
      cost_amount: ""                # 費用の額（円。数だけ）
      cost: 追加の見積もりが要る        # 費用の内訳
      quality: ""                    # 品質への影響（試験のやり直し・移行への影響など）
    decision: ""                     # 承認 / 却下 / 保留（空きは判断の前）
    decided_by: ""                   # 判断者
    decided_on: ""                   # 判断日
    meeting: ""                      # 会議体
    approved_vendor_by: ""           # 受託側の責任者の承認（人）
    approved_vendor_on: ""           # 受託側の承認日
    approved_client_by: ""           # 発注元の責任者の承認（人）
    approved_client_on: ""           # 発注元の承認日
    contract: ""                     # 範囲内 / 追加費用
    contract_change: ""              # 要 / 不要（契約の条件〈納期・委託料・条項〉に影響するか）
    contract_signed_on: ""           # 変更契約の締結日（要のとき）
    fixed_version: ""                # 反映した版（承認した変更だけ）
    source: ""                       # 起票の元（指摘表の指摘・問合せ）
```

確認（`tools/change_log.py check`）: CH1 番号・起票日・依頼元・件名・種類の欠け（理由・優先度の欠けは警告）・CH2 番号の形と重なり・CH3 一覧に無い値・日付でない値・数でない費用の額・CH4 判断の記録（判断者・判断日・会議体。承認は影響・日程と費用の有無・費用の額・基準にした版・契約の扱い・契約の変更の要否も）の欠け・CH5 起票から 14 日たつのに判断が無い・CH6 承認していないのに反映した版がある・CH7 指摘表の要望と範囲を変える問合せの起票の漏れ・CH8 承認に受託側か発注元の承認（人と日）が無い（警告）／双方の承認の前・要る変更契約の締結の前に版に反映した（エラー）。

出力は「変更の一覧」「影響と承認」「判断ごとのまとめ」の 3 枚。影響の工数（`effort_days`。人日）は「影響と承認」に出して発注元が承認し、「判断ごとのまとめ」で合計する。

欄の元: IPA「情報システム・モデル取引・契約書（第二版）」第37条（変更管理手続）。1 項の変更管理書の記載事項（名称・提案の責任者・年月日・理由・詳細・費用の額・作業の日程・契約条件への影響）、2 項の双方の責任者の承認、3 項の「双方の承認で変更が確定し、契約の条件に影響する場合は変更契約の締結で確定する」。基準にした版と優先度は、IPA「ユーザのための要件定義ガイド 第2版」の要件の管理（ベースラインと影響の判断の基準）による。

## business-requirements.yaml（業務要件）

```yaml
processes:                           # 業務フロー
  - id: BP-01
    name: 受注
    as_is: [電話・FAX で受ける, 紙の受注票に書く, 事務が基幹に手で入れる]
    to_be: [営業が画面で登録する, システムが与信を確かめる, 出荷指示を作る]
items:
  - id: BR-001
    title: 受注入力の二度手間をなくす
    purpose: 受注から出荷指示までの時間を短くする
    target_roles: [SH-01, SH-02]     # 誰の業務か（ステークホルダー一覧の ID）
    process: BP-01
    problem: 紙と基幹への二重の入力で、1 件あたり 10 分かかる   # 文書では「課題」と出る（2026-12-20。項目名は problem のまま）
    change: 営業が 1 回登録すれば出荷指示まで進む
    volume: {count: "1 日 300 件", peak: "月末は 2 倍", when: "平日 8〜20 時", where: 本社と営業所}
    kpi: [{name: 受注から出荷指示までの時間, target: "TBD", inquiry: INQ-003}]
    rules: [与信の残りを超える受注は保留にする]
    system_scope:
      - {step: 受注登録, by: システム}
      - {step: 与信の超過の承認, by: 人}
    continuity: システムが止まったときは紙の受注票で受け、復旧後に登録する
    requests: [RQ-001, RQ-002]       # つながる要望（要件にした RQ は必ずどこかの BR に入れる）
    terms: [TM-001]
```

全体に効く非機能の根拠には `BR-000`（全体）を使ってよい。`BR-000` は書かなくても在るものとして扱う。

### 状態の遷移（業務の対象が状態を持つとき）

業務の対象（受注・出荷・請求など）の状態と遷移は、**業務要件の業務フローの側**（`processes` の各 BP）に `states` と `transitions` で書く。機能要件（FN）からは `process: BP-NN` で指すだけにし、同じ遷移を 2 か所に書かない。設計ではエンティティの `states` に引き継ぐ。

```yaml
processes:
  - id: BP-05
    name: 請求
    subject: 請求書                  # 状態を持つ単位（請求書ごとか明細ごとかをここで決める）
    states: [作成, 確定, 送付済, 入金済, 取消]
    transitions:
      - {from: 作成, to: 確定, by: 営業事務, when: 締めの処理, rule: "金額が 0 でない"}
      - {from: 確定, to: 取消, by: 経理, when: 誤りが見つかった, rule: "入金前に限る", decided_by: []}
    inquiry: []                      # 遷移が決まっていなければ問合せを指す
```

**状態遷移図**。業務の対象（`of`。無ければ `subject`）ごとに 1 枚の図になる（スライドと HTML で同じ形）。同じ対象の状態が 2 つの業務にあれば 1 枚にまとめ、同じ遷移は 1 本にする。
状態の箱は 1 つずつ、上の段が普段の流れ、下の段が脇道（保留・取り消しなど）。始まりは黒丸、終わり（出ていく遷移が無い状態）は二重丸。

| 項目 | 意味 | 図での出方 |
|---|---|---|
| `order` | 状態の並び | 箱。`transitions` にだけ出る状態は後ろに足す |
| `main_path` | 普段の流れの状態の並び（任意）。始まりから終わりまで、保留や取り消しに進まないときに通る順 | 上の段・太い矢印。無ければ `order` と遷移から推し、P3 が推した並びを知らせる |
| `transitions[].label` | 矢印の短い字（任意）。「きっかけ［条件］」の形で、30 字まで | 矢印の字。無ければ `trigger` と `when` から、括弧の補足を外して作る |
| `transitions[].trigger` | きっかけ（出来事。「出荷の実績を受け取った」） | `label` が無いときの矢印の字 |
| `transitions[].when` | 条件（「通る」「限度を超える」「出荷指示と同じ数量」） | `label` が無いとき、矢印の字の［ ］の中 |
| `transitions[].by` | 誰が（SH の ID・「システム」・TBD） | 図には書かない。Excel の「状態」のシート（HTML は矢印か矢印の字にマウスを載せると出る） |
| `transitions[].decision` | 判断の問い（「販売の許可と与信は通るか」） | 図には書かない。Excel の「状態」のシート |

```yaml
    states:
      of: 受注
      order: [登録, 保留, 確定]
      main_path: [登録, 確定]
      transitions:
        - {from: （始まり）, to: 登録, trigger: 受注を登録する, by: SH-02}
        - {from: 登録, to: 確定, trigger: 登録の時に確かめる, decision: 販売の許可と与信は通るか, when: 通る, by: システム, label: 登録時の確認［通る］}
        - {from: 登録, to: 保留, trigger: 登録の時に確かめる, decision: 販売の許可と与信は通るか, when: 限度を超える, by: システム, label: 登録時の確認［限度を超える］}
        - {from: 保留, to: 確定, trigger: 超過を承認した, by: SH-19}
```

- 条件は `trigger` に混ぜず `when` に書く。上の例の `when: 締めの処理` は古い書き方で、きっかけ（`trigger`）にあたる
- `decision` は原本で問いの形が決まっているときだけ書く（推さない）
- 1 枚の目安は 12 状態・18 遷移まで。1 枚に入らなければ、箱を広げる → 段階どうしの移り方の 1 枚と段階ごとの枚に分ける（段階は普段の流れの順に区切る）→ その対象だけを表の枚（元の状態・移る先・きっかけ・条件）にする。字は切らない
- 遷移（`transitions`）がまだ無い対象は、箱だけを並べる（状態の並びも無ければ「まだ決まっていない」の表の枚）。どの対象も消えない
- 同じ 2 つの状態の間に、きっかけの違う遷移を何本書いてもよい（1 つの業務の中では食い違いに数えない）
- spec_check（P2・警告）: `decision` があるのに `when` が無い行、同じ判断の出口（行き先）が 1 つしか無い判断
- spec_check（P3・優先度は中）: 同じ対象の遷移か普段の流れが 2 つの業務で違う。直すか、`docs/00-project/check-waivers.yaml` に残す理由を書く
- spec_check（P3・優先度は低。止めない）: 推した普段の流れ、30 字を超える矢印の字、段階に分けた・表の枚にした対象（図 1 枚にするための直し方を添える）、遷移の無い対象、行き先の無い行、`main_path` の誤り、関わる機能が空の遷移
- `fn`（任意。2026-12-20 追記）: この遷移を起こす機能（FN の ID の並び）。システム要件定義書の Excel の「状態」のシートの「関わる機能」に出る。
  無ければ、その業務の機能（種類 機能）のうち、名前が遷移先か判断の言葉を分け合うものを推して「推定」と出す（推せなければ空）
- 文書: 図は業務要件定義書（スライド・HTML）。遷移ごとの表（業務・対象・遷移元・遷移先・きっかけ・判断・条件・誰が・関わる機能）は
  システム要件定義書の Excel の「状態」のシート（業務と対象のプルダウン・絞り込みつき）

## functional-requirements.yaml（機能要件）

```yaml
items:
  - id: FN-001
    name: 受注登録
    kind: 機能                       # 機能 / 帳票 / データ / 外部IF（画面は下の screens に書く。2026-12-20 で種類「画面」は廃止）
    br: [BR-001]                     # 根拠の業務要件（1 つ以上。多対多）
    description: 営業が得意先・商品・数量・納期を入れて受注を登録する
    # 設計に要る項目（空なら問合せの候補になる）
    inputs: [得意先, 商品, 数量, 希望納期]
    outputs: [受注番号, 受注の状態]
    rules: [与信の残りを超えたら保留]
    volume: "1 日 300 件"
    roles: [営業]
    exceptions: [得意先が取引停止なら登録できない]
    # 機能要件のシートの欄（下の「機能要件のシートと守る原則」。project.yaml の anchor_businesses に書いた業務だけ。無くてもよい）
    when: [出荷指示を送る前に、変更の連絡を受けたとき]   # いつ。業務フローと業務要件から引けない分だけ
    main_br: BR-001                  # 主の業務要件（br の中の 1 つ）。br が 2 つ以上で、業務フローの手順から 1 つに決まらないときだけ
    principles:                      # 守る原則（5 つまで）
      - number: 1                    # 番号。付けたら変えない・使い回さない
        text: 与信の限度を超えた受注は、断らずに保留にする。
        basis: [{name: 与信の限度, inquiry: [INQ-003]}]   # 根拠。名前と、問合せ inquiry・決定 decided_by・文書 source のどれかの ID
        status: 案                   # 案 / 採用（採用は人が選んだもの。書かなければ案）
    principles_retired: []           # やめた原則 [{number: 3, reason: やめた理由}]。ほかの番号は詰めない
    no_screen: 処理のみ               # 任意。画面を持たない機能要件だけ。画面の代わりに何で作るか（機能と画面の対応の表の右の列）
  - id: FN-020
    name: 入金明細の取込
    kind: 外部IF
    br: [BR-005]
    description: 銀行の入金の明細を受け取る
    counterpart: 銀行                 # 任意。相手（名前に「{相手}からの」や末尾の括弧が無いときに書く。図の列になる）
    direction: in                     # 任意。in（相手から受ける）/ out（相手へ送る）/ both。無ければ名前から読み、読めなければ矢じりを付けない

screens:                             # 想定の画面一覧（要件定義の段。2026-12-19 追記）
  - id: SC-01
    name: 受注登録
    label: 受注登録                   # 任意。20 字以内（図の箱と表の画面の欄に出す）
    summary: 電話・FAX の注文を登録      # 任意。画面と使う人の表の「できること」の 1 行。無ければ purpose の最初の文
    group: 受注                      # 任意。画面と使う人の表の「業務」の組の名前。無ければ bp の最初の業務の名前
    users: [SH-02]                   # 使う人（SH の ID。社外の人も）
    purpose: 電話・FAX で受けた注文を受注として入れる   # 文に ID（FN・SH・INQ）を書かない。つながりは下の項目で持つ
    type: 登録・更新                  # メニュー / 検索と一覧 / 照会 / 登録・更新 / 承認 / 帳票の出力 / ダッシュボード / マスタの保守 /
                                     # 利用者と権限 / 通知 / 設定 / ログイン・認証 / 取り込み（docs/lists.yaml の screen_type。旧「一覧」は検索と一覧）
    device: [PC]                     # PC / スマートフォン / タブレット（複数可）
    functions: [FN-001, FN-007]      # この画面で使う機能（kind 機能の FN）
    to: [SC-02]                      # 遷移先の画面（任意。2026-12-20）。書けば画面の遷移図に実線で出る。[] は「遷移なし」
    fn: FN-002                       # 旧: kind 画面の FN（移し終えたら外す。下の「種類『画面』の廃止」）
    bp: [BP-01]                      # 使われる業務
    status: 想定                     # 要件定義の段は「想定」。設計で確定する
    source: [RFP-013]
    inquiry: []                      # 画面の有無・分け方が決まらないときの問合せ・未決（question も可）

screens_excluded:                    # 共通の画面の点検表（templates/checklists/common-screens.yaml）で「要らない」とした項目と理由
  - {id: CS-08, reason: 操作の記録は情報システム部が DB から直に見るので画面にしない}
```

### 機能要件のシートと守る原則（`when`・`main_br`・`principles`・`principles_retired`）

`project.yaml` の `project.anchor_businesses` に書いた業務は、業務ごとの基本設計書（DOC-D03）の「機能」のシートが「機能要件」のシートになり、機能ごとに、誰が・いつ・何のために行う作業かと守る原則が出る。書いていない案件・業務は今までどおり。決まりは `.claude/rules/spec-anchor.md`。

| 項目 | 引く元 | 機能要件に書くとき |
|---|---|---|
| 支える作業・誰が | 業務フローの手順（`fn`・`actor`）と `roles`・ステークホルダーの `location` | 手順に出てこない機能は `roles` を書く |
| いつ | 前の手順と分かれる条件・主の業務要件の `volume.when` | 手順に出てこない機能と、手順のほかの場面は `when` に書く |
| 何のために | 主の業務要件の `purpose` と `kpi` | 主が 1 つに決まらないときは `main_br` を書く |
| 守る原則 | `principles` と、機能一覧の `principle_checks`（確かめ方） | 案は AI が書き、`採用` は人が選ぶ。1 つも無ければ、文書に「（まだ決めていない）」と出る |
| 決まり・例外 | `rules`・`exceptions`（番号は並び順で付く。原本に書かない） | 今までどおり |

- 根拠の文は、問合せの状態から決まる。回答済・反映済なら「発注元の回答（名前）」、回答が無ければ「開発側の仮置き（発注元の回答待ち）」。回答が入れば、原本の原則を直さなくても表示が変わる
- 検査は FA1（誰が・いつ・何のために。`when` は文、`main_br` は業務要件の ID 1 つで書く）・FA2（数・番号・根拠）・FA3（確かめ方）。設計の凍結で止める。人が選んだ原則が 1 つも無い機能は、凍結の検査で 1 行ずつ知らせる（FA2.採用。止めない）
- これらの欄を初めて書いただけの変更は、影響の確かめ（`impact.py`）で「欄を足しただけ」と数え、要確認にしない。範囲（`anchor_businesses`）を書いて凍結した後は、文の変更・追加・削除も、初めて書いた欄も要確認になる。範囲を書いてから凍結（`spec/vN`）するまでは、比べる版が要件の承認の版（`req/vN`）でも、初めて書いた欄は要確認にならない（凍結をしていないため）。その後の変更は、`--record` で影響の確かめを記録した後から要確認になる。記録（`impact-reviews.yaml` の `added`）に残した欄の指紋と比べるためで、手で書き換えない。記録していない間の変更は「欄を足しただけ」のままになる。原則の並べ替えは変更に数えない

### 想定の画面一覧（`screens`。2026-12-19 追記）

システム要件に「何がどう作られるか」を見せるため、要件定義の段で画面の一覧と、各画面に載る機能を書く（オーナー指摘 2026-12-19）。

- 書くのは fr-analyst。人が画面で操作する機能（業務フローの `means: screen` の `fn`、`roles` が人の FN）は必ずどれかの画面に載せる
- 文（`purpose`）に ID を書かない。人は `users`、機能は `functions`、問合せは `inquiry` で持ち、文書では呼び名・名前で出る（人を ID で見せない。オーナー 2026-12-19）
- 画面の数は推して増やさない。RFP と業務フローから言えるもの（業務の画面）を先に書き、**その後で共通の画面の点検表で足す**（下）。
  分け方が決まらないものは 1 つの画面にまとめて `inquiry`・`question` を添える
- 画面の項目・入力チェックは書かない（設計）。遷移は大まかに `to` で書いてよい（細かな遷移は設計）。設計の ux-designer は `docs/02-design/02-screens/screens.yaml` で **SC の ID を引き継いで** 確定する（分ける・まとめるときは `from: [SC-01]` で元を書く）
- 文書: DOC-R02 の「画面（想定）」の章に、画面と使う人の表（行が画面・列が使う人。社内は業務ごと、社外の人の画面と共通の画面は別の表）と、機能要件と画面の対応の表が出る（HTML の図 `screen_map` とスライドは同じ組み立て `tools/screen_table.py`）。HTML には画面数の内訳と画面の一覧の表も出る。設計の画面一覧（DOC-D13）は設計の screens.yaml から作る（要件の想定の画面の種類を引き継ぐ）
- 検査（spec_check の V）: V1 画面の `functions`・`fn`・`users`・`bp`・`to` が原本に無い（エラー） / V2 人が画面で使う FN がどの画面にも無い・screens が無い（警告。`--release req` では screens が無いとエラー） /
  V3 種類「画面」の機能要件が残っている・共通の画面が無い・`screens_excluded` に理由が無い（警告） /
  V5 画面を持たない機能要件（`kind` が 外部IF・データ のほか）に `no_screen` が無い・TBD（警告。低）
- 画面を持たない機能要件には、機能要件の行に `no_screen: 処理のみ` のように、画面の代わりに何で作るか（処理のみ・外部 IF・データ・帳票など）を書く。帳票を画面から出すなら、その画面の `functions` に帳票の FN を足す。10 字ほどの短い言葉にする（長いと対応の表の行が高くなる）。書かなければ（TBD・未定も同じ）、対応の表は、種類が 外部IF・データ・帳票の行にはその言葉を、ほかの行には「未記入」を出し、注に未記入の件数を出す
- 使う人の列の見出しは参画者の表の `abbr` → `label` → `role`。列が狭いので、長い役割には `abbr` を書く

### 種類「画面」の廃止（2026-12-20）

画面は `screens`（画面一覧）に一本化した。機能要件の `kind` に「画面」は書かない。残っている行は spec_check V3 が警告し、移し方を出す。

- 画面一覧に同じ画面があれば、その FN に `status: 削除` と `replaced_by: SC-NN` を書く（ID は使い回さないので行は消さない）。画面の `fn` を外し、
  業務フローの手順の `fn` からもその FN を外して、載る機能（画面の `functions`）を指す。説明・入力・出力・例外で画面一覧に無いものは、載る機能の行か画面の `purpose` に移す
- 画面一覧に無ければ、画面を足してから同じようにする
- 文書: 機能要件の内訳は「機能要件 N 件: 機能・外部IF・データ・帳票。画面は想定 M（画面一覧）」。`status: 削除` の行は数えない・表に出さない

### 共通の画面の点検表（2026-12-20）

業務の機能から画面を起こした後、`templates/checklists/common-screens.yaml` の点検表で共通の画面を足す。

| ID | 共通の画面 | 見る条件 |
|---|---|---|
| CS-01 | メニュー（ホーム） | いつも |
| CS-02 | 検索と一覧 | 登録・更新か承認の画面がある業務ごと |
| CS-03 | 詳細照会 | 検索と一覧のある業務ごと（同じ業務の登録・更新の画面で兼ねてよい） |
| CS-04 | マスタ一覧・保守 | マスタの機能があるとき |
| CS-05 | 利用者・権限管理 | ログインの画面があるとき |
| CS-06 | 通知 | 機能・画面に「知らせ・通知・アラート」があるとき |
| CS-07 | ログイン | いつも |
| CS-08 | 操作記録照会 | 機能・非機能に「操作の記録・監査」があるとき |
| CS-09 | 取込結果確認 | 機能に「取り込めなかった・取り込みの結果」があるとき |
| CS-10 | パスワード再設定 | 機能・画面に「パスワードを忘れ・再設定・設定し直す」があるとき（2026-12-20 夕） |

- 無い画面は spec_check V3 が警告する。要らないなら `screens_excluded` に ID と理由を書く（理由が無いと V3）
- 画面の遷移: `to` を書いた画面は実線、書いていない画面は種類から推す（破線・「推定」）。推し方は 検索と一覧 → 同じ業務で使う人が重なる照会（無ければ登録・更新・承認）、
  照会 → 登録・更新・承認、ログイン → メニュー、メニュー → 他の画面から入らない画面。図は DOC-R02 の「画面（想定）」の章（HTML は SVG、スライドは図形。メニューが 2 つ以上なら枚・段を分ける）

### アプリとして要る機能の点検と「提案」の問合せ（2026-12-20 夕。オーナー指摘「パスワードを忘れた人どうするのか記載がない」）

業務の機能から機能要件を起こすと、業務には出てこないがアプリとして要る機能が抜ける。機能要件と画面一覧を起こした後に、
`templates/checklists/common-functions.yaml`（CF-NN）で抜けを見る。画面の抜けは上の共通の画面の点検表（CS-NN）で見る。

| まとまり | 項目（ID） | 見る条件 | どこに書くか |
|---|---|---|---|
| 認証とアカウント | パスワードの再設定（CF-01）・変更（CF-02）・仮のパスワードの変更の強制（CF-03）・ログアウト（CF-06） | ログインの画面がある | 機能要件・画面 |
| 認証とアカウント | 連続して失敗したときのロックと解除（CF-04）・操作が無いときのセッションの終わり（CF-05） | ログインの画面がある | 機能要件か非機能要件（回数・時間は非機能） |
| 認証とアカウント | 多要素認証の要否（CF-07）・パスワードの決まり（CF-08） | ログインの画面がある | 非機能要件（インフラ方針も見る） |
| 利用者と権限 | 利用者の停止（CF-09）・操作の記録を残すこと（CF-10） | ログインか利用者と権限の画面・承認がある | 機能要件（操作の記録は非機能でも可） |
| 通知 | 知らせる手段と宛先（CF-11） | 承認の画面・「期限・知らせ」がある | 機能要件 |
| データの取り込みと出力 | 一覧の出力（CF-12）・取り込めなかったデータの扱い（CF-13） | 検索と一覧の画面・取り込みがある | 機能要件 |
| 帳票 | 帳票の出し直しと形（CF-14） | 帳票の機能要件・画面がある | 機能要件（答えは設計の段でよい） |
| エラー | エラーのときの画面（CF-15）・同時に更新したときの扱い（CF-16） | 画面が 3 枚以上・登録・更新の画面がある | 機能要件（答えは設計の段でよい） |
| ヘルプ | ヘルプと問合せの窓口（CF-17） | 画面が 3 枚以上 | 機能要件・画面 |
| データの保存 | データを残す期間と消し方（CF-18） | 画面が 3 枚以上 | 非機能要件 |

「ある」とみなすのは、点検表の `match`（言葉）が書く場所の行の文に出てくるとき、か、行に `common: [CF-NN]` を書いたとき。

```yaml
# functional-requirements.yaml（機能要件）
items:
  - id: FN-048
    name: パスワードの変更
    common: [CF-02]                  # 点検表の言葉と書き方が違うときに、どの項目を満たすかを書く（任意）
    inquiry: [INQ-116]
functions_excluded:                  # 要らないとした項目。理由と、決めた問合せ（任意）を書く。次から点検も提案もしない
  - {id: CF-17, reason: 手引きは発注元が社内の掲示板で配り、問合せはいまのヘルプデスクを使う, inquiry: [INQ-122]}
```

手順（fr-analyst が段 3 で、ux-designer が設計で回す）:

1. `uv run python tools/common_check.py list` — 抜け（画面 CS と機能 CF）・当てはまった理由・提案の状態（未提案・候補・問合せの番号と状態）を出す
2. `uv run python tools/common_check.py propose` — 未提案の抜けを `shared/candidates/common-check.yaml` に `C-CC-NN` で書く（下の形）。発注元に聞くまでもなく足すもの・要らないものは、先に原本に書いてから回す
3. リードが段の終わりに `tools/inquiries.py merge` で `INQ-NNN` を振る（候補のファイルは消える）
4. 回答の後: 採用なら機能要件・画面一覧（非機能の項目は非機能要件）に足し、行の `inquiry` に問合せを書く。不採用なら `functions_excluded`（画面は `screens_excluded`）に理由と `inquiry` を書く
5. 同じ項目は二重に提案しない（問合せ一覧と候補の `from_check` に項目があれば飛ばす）。点検表に無い案件特有の抜けは、担当がふだんどおり問合せの候補に書く

```yaml
# common-check.yaml（置き場所は shared/candidates/。propose が書く。形は inquiries.yaml の items と同じ）
items:
  - id: C-CC-02
    kind: 提案                       # 問合せの種類（docs/lists.yaml の inquiry_kind）
    question: "本人がパスワードを変える手段がありません。ログインした後に本人が変える画面を用意する案でよいですか？（代案: 変更は管理者に頼む）"
    proposal: ログインした後のメニューから、今のパスワードと新しいパスワードを入れて変える画面を用意する
    alternatives: [変更は管理者に頼む（本人は変えられない）]
    reason: ログイン・認証の画面がある（ログイン）。漏れたと思ったときや、定めの期間ごとに、本人がパスワードを変えられない
    blocks: [SC-11]                  # 当てはまった行（根拠）
    stage: 要件
    due: TBD
    from_check: [CF-02]              # 点検表の項目。二重に提案しないために見る
```

- 検査: V3（共通の画面）・V4（アプリとして要る機能）が抜けを警告し、出した提案の状態（未提案・回答待ち・回答があるのに反映していない）を添える。`functions_excluded` に理由が無い・点検表に無い ID も V4
- 文書: 問合せ一覧（DOC-P11）に種類「提案」で並ぶ。Excel は「代案」「当てはまった理由」の列が出る（提案がある一覧だけ）
- 値（ロックの回数・セッションの時間・パスワードの長さ）は非機能要件で決める。考え方の裏付けは点検表の頭（NIST SP 800-63B-4）

## nonfunctional-requirements.yaml（非機能要件）

```yaml
items:
  - id: NF-01
    category: 性能・拡張性           # 可用性 / 性能・拡張性 / 運用・保守性 / 移行性 / セキュリティ / システム環境・エコロジー
    requirement: 受注登録の応答
    target: "2 秒以内"
    measure: 登録のボタンから結果の表示まで。同時 30 人のとき
    br: [BR-001]                     # 全体に効くものは BR-000 か RFP-NNN
    grade: {id: B.2.1.1, level: 3}   # 任意。IPA 非機能要求グレード 2018 の活用シートの項番と選ぶレベル（DOC-R11-IPA に入る）
```

## architecture.yaml（アーキテクチャ全体図と構成の案）

`diagram` に層・部品・流れを書くと、`tools/render.py` が全体図（SVG）を描く。`items` は構成の判断（選んだもの・理由・捨てた案）。

```yaml
meta:
  title: アーキテクチャ全体図
  renders_to: [{doc: DOC-R02, part: "4"}]
diagram:
  layers:                             # 上から下へ並ぶ
    - {id: L1, name: 利用者, components: [{id: web, name: 社内の画面}, {id: portal, name: 医療機関の画面}]}
    - {id: L2, name: アプリ, components: [{id: api, name: 業務の API, tech: TS-02}]}
    - {id: L3, name: データ, components: [{id: db, name: 業務の DB, tech: TS-03}]}
  flows:
    - {from: web, to: api, label: HTTPS}
    - {from: api, to: db}
items:
  - {id: AR-01, layer: アプリ, choice: "案: 1 つの Web のアプリ", reason: "", rejected: [], nf: [NF-01], source: [RFP-067]}
```

### サブシステム（`subsystems`。大規模で分けるとき。2026-12-20 追記）

システム要件定義書をサブシステムごとに分けて作るときだけ書く。**書かなければ今までどおり 1 冊**で作る。手順は `.claude/skills/req-team/references/subsystems.md`（`/req-team --mode 分割`）。

```yaml
subsystems:                           # 定義は architecture.yaml に置く（system-architect が持つ）
  - id: SS-01                         # SS-NN（2 桁）。一度付けたら変えない。版の ID は DOC-R02-SS01 になる
    name: 受注と出荷                   # 版の題「システム要件定義書（受注と出荷）」とファイル名になる
    label: 受注と出荷                  # 図の箱の短い名前（20 字以内。無ければ name）
    scope: 医療機関の注文の受け付けから出荷の実績まで
    owner: 開発側の受注と出荷のチーム   # 役割か記号（SH-NN）。名前は書かない
    processes: [BP-01, BP-02]          # 受け持つ業務。割り当ての案（subsystems.py suggest）の元になる
    links: [{to: SS-02, what: 出荷の実績（請求の元になる売上）}]   # 渡すもの。図の矢印と表になる
  - {id: SS-02, name: 請求と入金, scope: 締めと請求書の発行・入金の消し込み, owner: 開発側の請求と入金のチーム, processes: [BP-05]}
subsystems_common:                    # 共通の部分（任意）
  owner: 開発側の要件定義チーム（アーキテクト）
  scope: ログインとメニュー・非機能要件・アーキテクチャ・技術スタック・用語
```

システム要件の行には、属する先を `subsystem` で書く。

| 書き方 | 意味 | 載る版 |
|---|---|---|
| `subsystem: SS-01` | 1 つのサブシステムに属する | その版 |
| `subsystem: [SS-01, SS-03]` | 複数に属する（どちらの業務にも要る） | 属する全部の版。全体の版に「複数に属する行」の表が出る |
| `subsystem: 共通` | 全サブシステムに共通（ログイン・メニュー・全体をつなぐ機能） | 全体の版 |
| 書かない | 機能要件（`items`）・想定の画面（`screens`）は**割り当て漏れ**（H1）。非機能要件・アーキテクチャ・技術スタックは共通 | 全体の版 |

- 割り当てが要るのは機能要件と想定の画面。非機能要件・`architecture.yaml` の `items`・技術スタックは書かなければ共通（サブシステムに固有の非機能要件だけ `subsystem` を書く）
- 問合せ・用語・範囲は割り当てを書かない。サブシステム別の版の問合せは、その版の行が指す・その版の行を止めているものに自動で絞る
- `共通` と `SS-NN` を同時に書かない（H2）
- 検査（spec-check の H。ふだんは警告、`--release req` ではエラー。ID の形と重複は常にエラー）:
  - H1: 割り当ての無い機能要件・画面
  - H2: 定義に無いサブシステムを指す・定義が無いのに `subsystem` がある・共通と両方を指す
  - H3: 定義の形（ID の形・重複・名前・範囲・持ち主・知らない業務・つながりの先。label が 20 字を超えると警告）
- 人が読む面では、`subsystem` はサブシステムの名前で出る（ID や項目名は出ない）

## tech-stack.yaml（技術スタックの案）

要件定義では**案**、設計で**確定**する（設計の `docs/02-design/00-architecture/tech-stack.yaml`。同じ `TS` の ID を引き継ぐ）。

**既定**（理由が無い限り変えない。変えるときは `reason` に書き、決定の記録に残す）: 開発の環境は Ubuntu（Linux）と Docker、RDB は PostgreSQL。それ以外は要件に合わせて選び、理由を `BR`・`NF` の ID につなぐ。

```yaml
meta:
  title: 技術スタックの案
  renders_to: [{doc: DOC-R02, part: "5"}]
items:
  - id: TS-01
    layer: 開発の環境                  # 開発の環境 / 言語 / 画面 / API / RDB / バッチ / 認証 / 帳票 / 監視 / 実行の基盤 など
    choice: Ubuntu + Docker（Docker Compose）
    status: 案                         # 案 / 確定（確定は設計チーム）
    default: true                      # 既定のまま
    candidates: [Ubuntu + Docker]
    reason: 既定
    rejected: []
    nf: []
    br: []
  - id: TS-03
    layer: RDB
    choice: PostgreSQL 17
    status: 案
    default: true
    reason: 既定。受注から請求までを 1 つのトランザクションで守る（NF-13）
    rejected: ["MySQL: 既定から外す理由が無い"]
    nf: [NF-13]
    inquiry: [INQ-070]                 # 提供元・地域が未決なら問合せにつなぐ
```

## plan.yaml・risks.yaml・estimate.yaml

選択肢（`status`・`kind`・`impact`・`likelihood` 等）の値の一覧は `docs/lists.yaml` にある。Excel ではプルダウンになり、spec_check の L1 が一覧に無い値を警告する（フェーズゲートの版では エラー）。値を増やすときは lists.yaml に足す。

```yaml
# plan.yaml
meta: {title: PJ 計画, renders_to: [{doc: DOC-P01, part: "1"}, {doc: DOC-P01, part: "4"}]}
project_goals: {policy: "", items: []}   # 開発側の PJ の目標と達成基準（下の「PJ の目標と運営」の節。PJ 計画書の最初の頁）
purpose: ""                          # 発注元の業務の目的（RFP の写し）。project_goals とは別
management: {}                       # PJ の運営（品質管理〜レビュー管理の節。PJ 計画書の第 4 部）
team: [{role: PM, who: SH-03}]
staffing: [{team: 実装（いちばん多い月）, count: 14, side: 開発側}]   # 任意。計画の人数。名だけで持ち、人日・人月は書かない。計画の見直し（DOC-P21）の体制の差に出る。無ければ「人数は原本に無い」と出る
schedule: [{wbs: "1.1", task: 要件定義, start: TBD, end: TBD, after: [], deliverable: "", owner: PM, status: 未着手}]   # status は任意（一覧 wbs_status）。after は先に終わる行の WBS 番号（前の書き方の depends_on も読む。「作業の前後関係」の節）
wbs: {items: []}                     # 詳細な WBS（L2〜L6 と予実。WBS の Excel DOC-P02）。下の「詳細な WBS」の節
milestones: [{name: 要件の承認, date: TBD, gate: req/v1}]   # 任意で actual（終わった日）を足すと、フェーズ完了の報告の実績に出る
master_schedule:                     # 大日程（フェーズ単位。月ごとの列に矢羽根で描く。PJ 計画書 DOC-P01 の 1 部の先頭）
  from: "2027-03"                    # 表の最初の月（YYYY-MM）。無ければフェーズの最初の月
  to: "2028-03"                      # 表の最後の月
  phases:                            # 上から順（左から右へ流れる）
    - {id: PH-1, name: 要件定義, start: "2027-03", end: "2027-05", wbs: ["2"], gate: req/v1, status: 仮}
    - {id: PH-2, name: 設計, start: "2027-06", end: TBD, wbs: ["3"], gate: spec/v1, status: 仮, inquiry: INQ-027}   # 決まっていない月は TBD（破線の矢羽根と「未決」の札）
  # milestones は上の milestones をそのまま使う（date の月の列に◆）
meetings: [{name: 定例, cadence: 週 1, members: [SH-01, SH-03], purpose: 進み具合と問合せの回答}]
onboarding:                          # 任意。途中から入る開発側の人の受け入れ（案件概要 DOC-X05 の 8 章。2026-12-25 追記）
  contact: {who: SH-16, where: "案件の連絡の場（チャットの部屋の名前など）"}   # 質問の窓口。who は人の ID か役割。無いと案件概要に「質問の窓口が決まっていない」と出る
communication: {inquiries: 問合せ一覧（Excel）を週 1 で送る, minutes: 共有の場の「議事録」のフォルダに置く}
quality: {reviews: 要件定義書は内部レビューの 4 観点 + 客先との読み合わせ}
change_control: ""
assumptions: []
# risks.yaml（source は全行に付ける。何から見つけたか）
meta: {title: 課題・リスク, renders_to: [{doc: DOC-P01, part: "2"}]}
items:
  - {id: RK-01, kind: リスク, text: "", source: [INQ-005], impact: 中, likelihood: 中, response: "", due: TBD, owner: PM}
  - {id: IS-01, kind: 課題, text: "", source: [Q-03], response: "", due: TBD, owner: PM, status: 対応中}   # status は任意（一覧 risk_status）
# estimate.yaml
meta: {title: 見積もり, renders_to: [{doc: DOC-P01, part: "3"}]}
items:
  - {id: ES-01, wbs: "2.1", effort_days: TBD, basis: "", assumptions: []}
```

### 見積の算出（`scope_basis`・`rates`・`work_days`・`calculated`。2026-12-20 追記）

規模 × 規模の単位あたりの日数 × 単金 で費用を出すための節。`tools/estimate.py` が書き、計算する（手で足し算しない）。人と対話して直すのは Skill `/estimate`（モード: 単金の設定・作業日数の設定・算出）。WBS ごとの工数（`items` の ES）は estimator の積み上げで、算出は別の見方として並べる（算出が ES を書き換えることはない）。

```yaml
# estimate.yaml（meta の直後に置く。estimate.py init が足す）
scope_basis:                          # 見積の前提: 何画面・何機能分の見積か
  sizes:
    - {unit: 画面, count: 13, from: 画面一覧}                       # count は estimate.py sizes --update が画面一覧・機能要件から数える
    - {unit: 機能, count: 26, from: 機能要件（種類が機能）}           # 帳票・外部IF・データも機能要件の kind で数える
    - {unit: 移行データ, count: 9, from: 原本から数えられない, reason: "移すデータ 9 種"}   # 数えられない単位は sizes set で決め、理由を書く
    # 数えた数と違う数で見積もるときは、count を残して override と reason を足す（例: {unit: 画面, count: 13, from: 画面一覧, override: 15, reason: "…"}）
  change_note: "要件の承認の後に増える画面・機能は、会議体で認識を合わせたうえで変更管理台帳で管理する。前提の数を超える分は、追加の費用になる場合がある"
rates:                                # 単金（円・税抜）
  unit: 人月                          # 人月（既定）/ 人日。人月なら days_per_month で割って 1 人日あたりにする
  days_per_month: 20
  roles:
    - {role: SE, rate: 1300000, basis: DC-011}   # 根拠は決定の記録（DC）。既定値（templates/estimate/defaults.yaml）は架空の目安
work_days:                            # 作業日数の標準（人日）
  basis: "架空の目安（過去の案件の実績ではない）"   # 出どころ
  steps: [作成, 内部レビュー, 内部指摘の修正, 客先レビュー, 客先指摘の修正]   # WBS の L6 と同じ名前・同じ並び
  types:
    - key: 基本設計-画面              # 作業の種類（一意）
      name: 画面の基本設計            # 人が読む面に出す名前
      phase: 基本設計                 # WBS の L1 の名前（前方一致で突き合わせる）。フェーズの原本の 1 フェーズにする（束ねの「設計」「テスト」は phases --write が既定の分け方に置き換える）
      size: 画面                      # 規模の単位（scope_basis の unit）。式 = 規模に依らない
      per_unit: {作成: 1.4, 内部レビュー: 0.2, 内部指摘の修正: 0.2, 客先レビュー: 0.2, 客先指摘の修正: 0.2}   # 1 単位あたり（L6 ごと）。数 1 つでもよい
      role: SE                        # 単金を当てる役割。複数なら roles: {プログラマ: 0.8, SE: 0.2}
      wbs: ["3.1"]                    # 任意。対応する WBS の番号
      split_from: 設計-画面           # 既定の作業だけ。前の版の束ねた作業の key（phases --write が、既定のままの前の作業をこの行たちに置き換える）
    - {key: プロジェクト管理, phase: プロジェクト管理, ratio: 0.12, roles: {PM: 0.6, PMO: 0.4}}   # 他の作業の日数の合計に掛ける（of: [フェーズ] で絞れる）
calculated:                           # estimate.py calc --write が書く。手で直さない。次の diff の「前回」
  calculated_on: "2026-12-20"
  days: 1410.1
  amount: 87647420
  by_phase: [{phase: 基本設計, days: 140.0, amount: 9310000}]
  by_type: [{key: 基本設計-画面, days: 65.0, amount: 4225000}]
  sizes: [{unit: 画面, count: 13}]
# 以下は人が書く節（社内用の見積内訳 DOC-P90 にだけ出る。2026-12-20 追記）
method:
  common_assumptions: ["…"]           # 客先向けの前提（PJ 計画書に出る）。単金・1 人日の単価・役割ごとの人月は書かない（spec_check K5）
  internal_notes: ["役割ごとの単価: …"] # 社内だけの前提（単金・役割の組み合わせ・人数 × 期間の積み上げなど）
gap_reasons:                          # 計画値（items × 1 人日の単価）と算出の差の理由。phase は工程の名前か WBS の番号、全体は 全体
  - {phase: 運用保守, reason: "計画値は 3 か月 × 4 名。算出の既定は 60 人日"}
  - {phase: 全体, reason: "…"}
reserves:                             # 予備費・リスクの積み。客先向けの金額に入れず、社内の見込みとして持つ
  - {name: 予備費, kind: 予備費, ratio: 0.05, basis: 自社の目安}                         # ratio は開発の金額（計画値）に掛ける
  - {name: 仮置きの要件の手戻り, kind: リスク, amount: 3000000, basis: "…", risks: [RK-01]}   # 金額で置いてもよい
pricing:                              # 社内の値付けの前提（客先向けの文書に出さない。PK4。社内用の見積内訳に原価・提示額の目安・今の金額との差が出る）
  margin_rate: 0.2                    # 利益率の想定（利益 ÷ 提示額）
  cost_ratio: 0.7                     # 任意。開発の金額に対する原価の割合（無ければ開発の金額を原価として見る）
```

#### 人ごとの工数と金額（指摘 141。`estimate.py calc` が内訳の後に出す）

```yaml
# estimate.yaml（任意）
members:                              # 担当者ごとの役割と単価（rate は 1 人月の単価の上書き。無ければ役割の単価）
  - {person: SH-16, role: PM}
contracts:                            # 契約を工程で分ける案件だけ。phases は大日程の番号か名前
  - {name: 要件定義, phases: ["2"]}
# plan.yaml の wbs: 行と作業に effort（人日。任意）と role（任意）
#   - {phase: "2", deliverable: …, person: SH-16, effort: 12}
#   - {phase: "3", …, effort: 10, steps: [{step: 作成, effort: 8}, 内部レビュー]}   # 残りは L6 の比（wbs.split の段ごとの重み。日数ではない。無い段は 1）で割る
```

- 担当者は作業の `person`（無ければ開発側の個人の `by`、行の `person`・`by`）。発注元など開発側でない人は数えない。役割の枠は `SE1`・`SE2` の形
- 担当者の無い分は役割ごとの「未割当（SE）」にまとめ、止めずに知らせる。WBS に `effort` が 1 つも無ければ、規模からの算出の役割ごとの人日を未割当にする（見積は必ず出る）
- 人ごとに全体で 1 回、0.5 人月の単位で切り上げる（`contracts` があれば人 × 契約）。金額 = 切り上げた人月 × その人の 1 人月の単価を千円の単位で切り上げる
- `members`・`contracts` は社内の内部の節で、客先向けの文書には出さない（人の単価は K5 が探す数に入る）
- 表の行と合計に人日の出どころ（WBS の effort／規模の算出）を出す。WBS の effort が入っていない行があれば入っている行の割合を出し、WBS の effort の合計が規模の算出と 30% を超えて違えば知らせる（どちらも止めない）
- effort が一部の行にしか無いときは、工程と役割ごとに「規模の算出の人日 − WBS の effort」の正の残りを「未割当（役割）」に足す（出どころは「規模の算出の残り」。`contracts` があれば契約ごと）。工程をまたいで相殺しない。WBS の方が多い所は 0 にして知らせる。役割の分からない担当者の effort は SE として数え（単価も SE、SE の残りから引く）、「役割不明」として知らせる

- 人が読む面は 2 つに分ける（オーナー指摘 2026-12-20「単金は開発側の内部の管理。PJ 計画には載せない」・決定 96）
  - **客先向け（PJ 計画書の見積の章: HTML・スライド・公的な様式の Word）**: 見積の前提（規模の文と表・承認の後に増えた分の扱い）、開発の金額（工程ごとの金額と合計・税だけ）、そのほかの前提と含めないもの、費用と総額。**人日・単金・1 人日の単価・作業日数・役割ごとの工数は出さない**（人日と金額が並ぶと単金が割り出せる）。費用の行のうち単位が人月・人日のもの（保守など）は単価と数量を消し、金額だけを出す
  - **社内用の見積内訳（DOC-P90。PowerPoint。目録の audience: 社内）**: 規模 × 作業日数 → 工数、役割ごとの単金、工程・役割ごとの工数と金額、予備費・リスクの積み、計画値と算出の差と理由、前提と根拠（引用・自社の判断・架空の目安）、計画値の内訳（ES）。ファイル名が _ で始まり、Pages と成果物一覧に出ない（社内向けの _trace.html にだけ載る）
- 原本は見積の原本 1 つのまま。何をどこに出すかは生成器が決める（`tools/estimate.py` の `customer_parts`・`internal_model`）。項目名は出さない
- **客先に出す金額は千円の単位で切り上げる**（指摘 141・backlog 338）。開発の金額は工程（大日程の一番上の段）ごとに切り上げ、合計はその和。費用は行ごとに切り上げる（単価は変えない。USD の行は円にしてから）。年額を月額の棒にするときも切り上げ、年の総額は年額で数える。消費税は切り上げた税抜の合計に税率を掛け、もう丸めない。図とスライドの金額は円で書く（万円に直さない）。社内用の見積内訳も同じで、算出（規模からの検算）は作業の種類の行を役割ごとに切り上げ、工程・役割の表はその和。計画値の内訳の行は、工程ごとの和が工程の金額と同じになるように千円にする。`calculated`（原本に残した算出の控え）は書いたときの値のまま
- **客先の金額の基準**（決め 2026-12-24）: 予定の人日（`items`）× 1 人日の単価。`tools/estimate.py` の `AMOUNT_BASIS` の 1 か所で選ぶ。人ごとに 0.5 人月で切り上げる基準は、WBS に担当と人日が入った段で足して切り替える
- **人日を出す表と図には人月を並べる**: 「換算人月（人日÷N）」= 人日 ÷ N。N は `rates.days_per_month` の値で、見出しも同じ値から出す。小数 2 位。合計の行は人日の合計から換算する。人ごとに切り上げた「契約の人月（人ごとに 0.5 で切り上げ）」とは別の列にする。1 単位あたりの標準の日数と単価の欄は対象にしない。客先向けの文書は人日も人月も出さない（決定 96）
- spec_check: K2 作業の種類が使う役割に単金が無い（エラー）/ K3 作業の種類に作業日数が無い・規模の単位の数が前提に無い（エラー）、前提の単位を使う種類が無い・フェーズが WBS の L1 に無い・WBS の L1 に当たる種類が無い・WBS の L5 の名前（plan.yaml の `wbs.steps` と `wbs.items` の `steps`。「客先レビュー（2 回目）」のように頭が同じ名前は同じ作業）が `steps` に無い（警告）/ K4 前提の数（count）が画面一覧・機能要件の件数と食い違う（警告。`--release req` ではエラー）・上書きに理由が無い・前提の文が無い・数が決まっていない（警告）。`rates`・`work_days`・`scope_basis` のどれも無い原本は見ない / K5 客先向けの文書に単金が出ている（エラー）: 見積の原本の客先に出る文（`method.common_assumptions` など。社内だけの節と `method.day_rate`・`internal_notes` は除く）と、`deliverables/` の生成物（名前が _ で始まる社内向けのファイル・フォルダは除く）から、単金の言い方（単金・1 人日あたり・役割ごとの単価など）と単金の数（役割ごとの単金とその日割り・1 人日の単価・人の作業の費用の単価）を探す。数は万円・千円・全角・漢数字・K・M・「160（万円）」などの書き方に依らず同じ値で比べ、数える物の名詞が直に続く数（160 万件）だけを除く（月・人・時間が続く「160 万 月額」は単金と読む）。客先にも出している費用の数と同じ数は見分けられないので数えない

## infra-policy.yaml（インフラ方針。`04-plan/`。2026-12-20 追記）

インフラ方針書（DOC-I01。HTML と PowerPoint）の原本。書くのは要件定義の段 4 の infra-planner。環境・クラウドとサービスの選定・可用性・バックアップと DR・セキュリティ・運用と監視・コスト・IaC と変更管理の**方針**を、非機能要件（NF）を根拠に決める。値と構成の詳細は設計のインフラ設計（`docs/02-design/07-infra/infra-design.yaml`）に書く。記載事項は `templates/checklists/infra-policy.yaml`（スライドの網羅と spec_check の I1 が見る）。

```yaml
meta: {title: インフラ方針, renders_to: [{doc: DOC-I01, part: "1"}]}
principles:                          # 方針の全体（文で読む。スライドは文の枚）
  - {id: IP-01, name: 国内に置く, text: "本番は AWS の東京の地域に置き、…", nf: [NF-37, NF-43], source: [AR-20]}
environments:                        # 環境の方針（図「環境の全体像」の元）。ID は設計・インフラのリポジトリの infra.yaml でも同じ
  - id: ENV-01                       # ENV-NN
    name: PoC                        # 必須。人が読む面は名前（ID は従）
    role: "要件定義の間に、画面の見え方を発注元と確かめる"   # 必須
    place: "Vercel ＋ Neon（東京）"   # 必須。既定の案は 本番 = AWS・PoC = Vercel + Neon（案件で変えてよい。変えたら理由を書く）
    built_when: "要件定義の間"        # 作る時期
    data: "架空のデータだけ"          # 入れるデータ
    deploy_mode: poc                 # 実装チームのデプロイのモードの出す先（local・poc・aws）。poc・aws の出す先は 1 つずつ
    promote_from: ENV-02             # 前の環境（ここで確かめてから上げる。図の実線の矢印）
    copies_from: ENV-05              # 写す元（待機の環境。図の破線の矢印）
    approval: "承認なし"              # 反映の承認
    status: 決定
    nf: [NF-33]
selection: [{id: IP-11, name: クラウド, policy: "AWS を使う", reason: "", nf: [NF-37], source: [AR-20], status: 決定}]   # クラウドとサービスの選定
cloud:                               # クラウドの構成図（第 2 部の図 cloud_overview）の枠。2026-12-21 追記
  provider: AWS                      # 提供元。AWS ならアイコンと AWS の枠の印を使う。ほかの提供元はアイコン無しの箱で描く
  env: ENV-05                        # どの環境の図か（設計の詳しい版は、この環境の行だけを重ねる）
  account: 本番のアカウント
  region: 東京（ap-northeast-1）
  zones: [ゾーン A（1a）, ゾーン C（1c）]   # 2 つ以上なら、ゾーンの帯を描く
components:                          # 構成の要素（図の箱）。ID は CP-NN
  - {id: CP-04, name: ロードバランサー, tech: ALB, area: public, zones: all, does: "2 つのゾーンのコンテナへ振り分ける", selection: [IP-12], source: [AR-21]}
    # area（置き場所の区画）: user（利用者）・edge（入口。地域の外）・public（公開のサブネット）・app（アプリのサブネット）・
    #   data（DB のサブネット）・regional（地域のサービス。VPC の外）・external（外部のシステム）。知らない値は I4 のエラー
    # tech は templates/icons/icons.yaml の名前か別名で書くとアイコンが付く。does は何をしているか（箱に出る短い文）
    # zones: all はすべてのゾーンに置く（2 つ目からのゾーンに写しの箱）。source は根拠の方式（AR）。技術の食い違いは I5
flows: [{id: FL-03, from: CP-03, to: CP-04, what: HTTPS}]   # 通信の流れ（図の矢印）。from・to は components の ID
availability: []                     # 可用性と冗長（行の形は selection と同じ: name・policy は必須、根拠は nf か reason）
backup: []                           # バックアップと DR（災害の対策の行は name に「災害」を含める。記載事項 IP.4.2）
security: []                         # セキュリティ。name に 認証・権限・暗号・ネットワーク・ログ の行を必ず置く（I1）
operations: []                       # 運用と監視
cost: []                             # コストの方針（金額は設計のコストの見積）
iac: []                              # IaC と変更管理（IaC で作る範囲・plan のレビューと承認・二重に設計しない）
nonfunctional:                       # 非機能要件とのつながり。インフラで受けない要件は meets に理由
  - {nf: NF-02, meets: "アプリと DB を 2 つのゾーンに置く", in_policy: [IP-21]}
open_questions: [{question: "", proposal: "", blocks: "", inquiry: [INQ-064]}]   # 未決
```

- クラウドの構成図の検査（spec_check。2026-12-21）: I4 は構成の要素が無い・提供元が無い・通信の流れが無い（警告。`--release req` ではエラー）と、ID の重なり・名前が無い・知らない区画・無い要素を指す流れ（いつもエラー）。I5（警告）は、要素の根拠の AR が方式設計に無い、AR が要素の技術と同じ種類（icons.yaml の category）の技術を挙げているのにどれとも違う、方式設計か技術スタックが挙げるクラウドが提供元と違う

- 検査（spec_check の I1）: 原本が無い（PJ 計画がある案件で警告）・記載事項の空き・セキュリティの観点の欠け・環境の欄（ID・名前・役割・置き場所）の欠けは警告で、フェーズゲートの要件の承認（`--release req`）ではエラー。方針の行に名前か方針が無い・知らないデプロイのモード・一覧に無い環境を指す・poc か aws の出す先が 2 つ以上はいつもエラー。可用性・セキュリティ・運用・保守性の NF がどこにも出てこないと警告
- 人が読む面に YAML の項目名を出さない（見出しは「環境の方針」「IaC と変更管理」など。デプロイのモードは「AWS へのデプロイ」などの言葉で出る）

## data-model.yaml（データモデル（概念）。`03-system/`。2026-12-20 追記）

業務が扱うデータのまとまり（エンティティ）と関連を、**属性に入る前に**俯瞰で決める（オーナー指示 2026-12-20「ER や DDL に入る前の、機能全体を俯瞰で見るためのモデル図」）。
文書はデータモデル（概念）DOC-R04（HTML と Excel。`tools/data_model.py`）。基本設計のエンティティ一覧（DOC-D17。論理）の出発点で、
設計のエンティティ定義は `concept: CE-NNN` でどの概念のエンティティから来たかを書く（`.claude/skills/design-docs/references/schemas.md`）。
書くのは data-architect（要件定義の段 3。機能要件が書けてから）。

```yaml
meta: {title: データモデル（概念）, renders_to: [{doc: DOC-R04, part: "1"}, {doc: DOC-R04, part: "2"}, {doc: DOC-R04, part: "3"}, {doc: DOC-R04, part: "4"}, {doc: DOC-R04, part: "5"}]}
areas:                               # 主題領域（データの大きなまとまり）。全体の図の箱になる
  - {id: DA-01, name: 取引先, kind: マスタ, summary: 得意先と請求先、与信の限度}   # kind: マスタ・トランザクション
  - {id: DA-02, name: 受注, kind: トランザクション}
    # er_columns: [[CE-001], [CE-002, CE-003]]   図の箱の置き場所（任意）。左の列から、列の中は上から。無ければ道具が並べる。設計の ER 図も同じ並びになる
items:                               # エンティティ（1 行 1 件。属性は書かない）
  - id: CE-001
    name: 得意先                      # 用語集の term と合わせる
    label: 得意先                     # 図の短い名前（任意）
    type: リソース                    # リソース・イベント・リファレンス・ルール（下の表）
    area: DA-01
    key: 得意先のコード               # 主な識別子（任意）
    summary: 注文を出す会社
    br: [BR-001]                     # 根拠の業務要件・機能要件（どの要件から起こしたか）
    fn: [FN-010]
    uses:                            # 業務 × エンティティ（業務の粒度の CRUD）。C を持つ業務が「作る業務」
      - {process: BP-07, ops: CRU}
      - {process: BP-01, ops: R}
    relations: []
  - id: CE-002
    name: 受注
    type: イベント
    area: DA-02
    br: [BR-002]
    uses: [{process: BP-01, ops: CRU}]
    relations:                       # 関連。card は「このエンティティ 対 相手」（1対1・1対多・多対1・多対多）
      - {to: CE-001, card: 多対1, what: 注文した得意先}   # card が空か決まった語でないと、図の端は「?」になる
```

| 種類 | 意味 | 出典 |
|---|---|---|
| リソース | 事業で使う人・物・場所・組織。出来事が起きるときに使われる側 | T 字形 ER 手法の解説（@IT「ゼロからのデータモデリング入門」第 8 回。リソース系・イベント系の 2 分） |
| イベント | 業務の出来事（受注・出荷・請求）。いつ起きたかを持ち、リソースを指す | 同上 |
| リファレンス | 他のデータを区分けする区分・コード | 参照データの定義（Wikipedia「Reference data」。DAMA-DMBOK 第 2 版を出典に挙げる。原典は未確認） |
| ルール | 業務の決まりを値で持つもの（単価・与信の限度） | 汎用版が足した分け方（出典は無い） |

- 主題領域の区分は、マスタ（人・物・組織・区分・決まり）かトランザクション（出来事の記録）か。全体の図で塗りを変える
- 相手の定義が無い関連と、相手（`to`）が空の関連は図に描けない。関連の一覧には「（定義なし）」「（相手が空）」の行で残る
- 関連は片方のエンティティにだけ書く（両方に書くと 2 本になる）。相手が他の主題領域でもよい（主題領域ごとの図では、白い箱で名前と主題領域だけが出る）。自分を指す関連（元の受注など）も書いてよい
- 1 つの主題領域のエンティティは 20 件までを目安にする（図が A3 の 1 頁に入る）。超えると図が頁に分かれるので、主題領域を分けられないかを先に考える
- 消すときは `status: 削除`（ID は使い回さない）
- spec_check: DM1 形（ID の形・重複・名前・知らない主題領域・業務はエラー。図の置き場所〔`er_columns`〕の形・知らない ID・重複・図に出ないエンティティは警告。関連の行の形が違う・相手（`to`）が空は警告で、`--release req` ではエラー。種類・区分・多重度が決まった語でないのは警告で、`--release req` ではエラー。`--release req` で原本が無いとエラー）/
  DM2 どの業務も使わず根拠の要件も無いエンティティ（警告。`--release req` ではエラー）・使う業務や作る業務の無いエンティティ・どのエンティティも使わない業務（警告）/
  DM3 ほかのエンティティとの関連が 1 本も無いエンティティ（警告。自分を指す関連は数えない）。関連の相手・根拠の要件・業務が無い ID を指すと Y3（エラー）

## decisions.yaml（決定の記録。`docs/00-project/`）

要件定義と設計の両方で使う。決めたことは消さない。置き換えるときは新しい決定を起こし、`supersedes` で前の決定を指す。

```yaml
meta:
  title: 決定の記録
  renders_to: [{doc: DOC-P14, part: "1"}, {doc: DOC-R01, part: "7"}]
items:
  - id: DC-001
    decision: 与信の限度を超えた受注は保留にし、与信の担当が承認したら確定する
    decided_on: 2026-12-19
    decided_by: PM（発注元の営業部長の回答を受けて）   # 役割で書く。名前は書かない
    basis: [INQ-001]                  # 根拠: 問合せ・RFP・議事録の場所
    affects: [BR-003, FN-002]         # 影響を受ける ID（tools/impact.py の起点になる）
    supersedes: []
    area: 業務                        # 任意。分野（一覧 decision_area）。無ければ affects の ID の種類から推す（要約の表に「推定」と出す）
```

- 全件は決定の記録（DOC-P14）の HTML と Excel（分野のプルダウン・フィルタ・見出しの固定）。PJ 計画書には要約だけ（件数・分野ごとの件数・影響する ID の多い 5 件。置き換えられた決定は除く）を出す（2026-12-20 オーナー指摘）
- 問合せが「回答済」になったら決定を 1 件起こし、問合せの `reflected_to` に `DC-NNN` を書く（無いと C1 の警告）
- `decision`・`decided_on`・`decided_by` が無い → C2（エラー）。`affects` が無い → C2（警告）。`affects`・`basis` の ID が無い → Y3

## revisions.yaml（改版の記録。`docs/00-project/`。2026-12-20 追記）

全部の成果物の改版履歴（PowerPoint は目次の前の 1 枚・HTML は末尾・Excel はシート「改版履歴」・公的な様式は様式の改訂の欄）の元。どの文書の章にも入らない（`meta` は要らない）。

```yaml
revisions:
  - version: req/v1          # この改版が付く承認のタグ（これから打つタグでもよい）
    date: 2026-12-19         # 省くとタグの日付
    docs: [DOC-R01, DOC-R02] # 省くと同じ頭（req・spec）の全部の文書
    approved_by: SH-01       # 版に 1 つ。人の ID（名前で出る）か、参画者の表にある役割の名前
    changes:                 # 直した件ごとに 1 つ。1 つが改版履歴の 1 行になる
      - {by: SH-11, summary: 要件定義の初版。業務フロー 9 つと機能要件 47 件, reviewed_by: SH-13}
  - version: req/v2          # 2 版目からは kind・reason・approved_by と、changes の by・place・summary・reviewed_by が要る
    kind: 内容               # 内容 / 誤字・体裁。開発側の PM が決める
    reason: 客先レビューの指摘
    approved_by: SH-01       # 誤字・体裁は開発側の PM、内容は発注元の承認者
    changes:                 # 同じ版を何人かで直したら、人と所ごとに分ける
      - {by: SH-11, place: 3 章・FR-012, summary: 受注の取り消しの条件を足した, reviewed_by: SH-13}
      - {by: SH-12, place: 画面一覧, summary: 取り消しの画面を足した, reviewed_by: [SH-13, SH-11]}
```

- **`changes`（だれが・どこを・どう直し・だれが見たか）**: 列は 版・日付・改版した所・変更の概要・改版者・レビュー者・承認者 の順に出る。`by`（改版者）と `reviewed_by`（レビュー者。何人かは並びで書く）は参画者の ID だけを書く。道具で直したときも、受け持つ人の ID を書く（道具の名前・Git の作者の名前は書かない）。誰か決まっていなければ人に聞く。`place` は章・シート・ID（初版は省くと「全体」）。承認は版に 1 つなので、`changes` の中に `approved_by` を書くと誤り
- **名前の出し方**: 名前は参画者の表（`stakeholders.yaml` の `name`）から引く。名前の分からない人は、役割だけの行を足してその ID を書くと「役割（名前は未確認）」と出る。同じ名前の人が 2 人いれば役割を添える。PJ を抜けた人も行は消さない（消すと過去の行の名前が引けず、エラーになる）
- **表紙の 作成者・レビュー者・承認者**: 別に書かない。作成者は初版の改版者、レビュー者と承認者はいまの版の行から引き、所属（側と部署）を添えて「この文書について」に出す。表紙の無い Excel は「改版履歴」のシートの 2 行目に出す。公的な様式は列を変えず、改版した所・レビュー者・承認者を改訂内容の文に添える
- **人の検査（spec_check の E4）**: 2 版目からの 改版者・改版した所・レビュー者 の抜けは、作業中は警告・フェーズゲートはエラー。`changes` の無い前からの記録も同じ（文に、付く文書・何件目か・書く項目が出る）。誤字・体裁だけの版はレビュー者を求めず「—」と出す。改版者・レビュー者の参画者の ID でない文字、承認者に直に書いた表に無い名前、表に無い ID はいつもエラー。初版の抜けは検査では言わず、文書に「未記入」と出る
- **レビュー記録表との突き合わせ**: 取り込んだ記録表に同じ文書・同じ版のレビューの記録があり、`reviewed_by` の人がその中にいなければ、成果物を作るときに警告する

- **2 版目からの改訂の種別と承認者**: `kind`（`内容` か `誤字・体裁`）・`reason`（改訂の理由）・`approved_by` を書く。種別は開発側の PM が決める（道具は決めない）。内容の改訂は発注元が承認し、誤字・体裁だけの直しは開発側の PM が承認して、直した箇所と改版履歴を発注元に知らせる（発注元が「内容の改訂だ」と申し出たら `kind: 内容` に直して承認を取り直す）。どちらも承認してからタグ `req/v2` を打つ（版の番号は飛ばさない。小さい版は作らない）。誤字・体裁と書いた版に行の追加・削除や数字・ID の変更があるとエラー（作業中でも）。言葉の意味が変わっていないかは道具では分からないので、承認する人が差分を読む。欠けは spec_check の E4（作業中は警告・フェーズゲートはエラー）と render の警告に出る
- 版の列は `v1`・`v2`（タグの番号）。タグを打つ前は `v(N+1)案` の行が足され、日付は作った日、変更の概要は次の版の `changes`（無ければ「未記入」）。2 版目からの行の概要の頭には改訂の種別、後ろには理由が出る
- タグの行の変更の概要には、前のタグからその文書の原本が変わったコミットの数を「〔原本の変更 N 件〕」と添える（git log）
- `render.py --check` は版・日付・「案」・原本の変更の数を比べない（タグを打っても作り直しを求めない）
- YAML として読めない・`revisions` が並びでない・`version` の無い行があると、黙って空にせず render がエラーを出し（改版履歴は空で続ける）、spec_check が E4（エラー）にする

## slide-points/{文書 ID}.yaml（スライドの上部に出す要点の文。`docs/00-project/`。任意。2026-12-26 追記）

スライドの続きの枚の上部に出す、その 1 枚の要点。`meta` は要らない。書く所は `tools/slide_points.py make` が作り、人は `text`（要れば `count`）だけを書く。書き方は `.claude/skills/customer-docs/references/slide-points.md`。

```yaml
points:
  - section: 範囲            # 目次の項目の名前（道具が書く）
    text: 出荷した後の業務を対象とする。返品から請求・入金・会計への連携までを、新しいシステムで扱う。
    count: {'3': （案）}       # 任意。文の中の「3 つ」が「（案）」のある行の数のとき
    rows:                    # どの行・図について書いたか（道具が書く。行の頭の文字: 中身の指紋）
      見出し 区分｜項目｜根拠: 91b0c4de
      対象｜返品と預託在庫の引き上げ｜問合せ一覧: 3f2a9c10
```

- 行の中身・行の順・表の見出し・枚の割り方のどれかが変わった文は出さず、`render.py` が警告、`render.py --check` がエラーにする

## impact-reviews.yaml（影響の確かめの記録。`docs/00-project/`。任意。2026-12-25 追記）

`tools/impact.py --stage 設計 --record` が足し、人が `tools/impact.py confirm` で確認済にする。手で行を足さない。どの文書の章にも入らない（`meta` は要らない）。

```yaml
items:
  - id: "FN-001>docs/02-design/01-functions/functions.yaml"   # 組の ID。「起点の ID>下流のファイル」
    origin: FN-001            # 起点: 前の段（決定・要件）のファイルの中で中身が変わった ID
    file: docs/02-design/01-functions/functions.yaml   # 下流: 後の段の文書のファイル
    stage: 設計               # 下流の段（設計 / 受け入れ / 単体テスト仕様）
    status: 要確認            # 要確認 / 確認済
    fingerprint: 3f2a…        # 起点の中身の指紋。中身がまた変わると確認済の組も要確認に戻る
    from: 1a2b3c4             # 比べた前の版（コミット）
    result: 直した            # 確認済のとき: 直した / 直さなくてよい
    by: SH-16                 # 確かめた人（人の ID か役割。名前は書かない）
    "on": 2026-12-25          # 確かめた日（キーは引用符で囲む。囲まないと YAML 1.1 で真偽値に化ける。道具は囲んで書く）
    note: "画面の項目名だけ直した"   # 任意
added:                        # 任意。「欄を足しただけ」と数えた欄の指紋（機能要件のシートを使う案件だけ。`--record` が足す）
  - {origin: FN-001, file: docs/01-requirements/03-system/functional-requirements.yaml, field: principles, fingerprint: 9c4e…}
```

- `added` は、次に回したときに、初めて書いた欄がその後に変わったかを見る。2 つの枝の記録を取り込むときは、両方の行を残す（同じ欄に違う指紋が並べば、その機能の下流を要確認にする）。行の並びでない・4 つの欄のどれかが欠けた行があれば、`impact.py` は所を言って止まり、記録を書かない。Git の前の版の行に戻す
- `items` は、2 つの枝の記録を両方残して同じ組（`id`）が 2 行並んでも、道具が 1 つにまとめる（確認済でない行を残すので、確かめ直す）。行の並びでない・`id` の無い行があれば、同じように所を言って止まる
- 注記の欄（`note`・`status` 等）だけの変更と、`renames.yaml` の言い換えだけの変更は起点にしない。根拠の参照（`basis`・`inquiry`・`decided_by` 等）はたどらない
- 案件概要（DOC-X05）の 13 章が文書ごとの要確認の組の数を出す。凍結とフェーズゲートの前に要確認の組を 0 件にする

## onboarding-log.yaml（参画の記録。`docs/00-project/`。任意。2026-12-25 追記）

途中から入った開発側の人ごとに 1 行。案件概要が効いたかを数えるための記録である。どの文書の章にも入らない。

```yaml
items:
  - joined_on: 2027-06-02     # 参画の日
    role: 設計の担当          # 役割（呼び名。名前は書かない）
    first_task_on: 2027-06-03 # 最初の作業に入った日
    answers: {where: 7, purpose_scope: 8, open_items: 6}   # 1 週目の終わりに 1〜10: どこに何があるか分かる／目的と範囲を説明できる／まだ決まっていないことを知っている
    unclear: "設計の課題の置き場所が分からなかった"   # 任意。分からなかったこと。PM が案件概要の欠けか原本の欠けかを振り分ける
```

## 目録の文書の項目（`docs/documents.yaml`。2026-12-20 追記）

| 項目 | 中身 | どこに出るか |
|---|---|---|
| `purpose` | なぜこの文書があるか（1〜2 文） | 「この文書について」の目的 |
| `summary` | 何が書いてあるか（章の名前を並べる） | 同じく概要 |
| `readers` | `[{who: 役割, why: 何のために読むか}]` | 同じく読む人 |
| `phase` | 関連の図の横軸のフェーズ（無ければ ID の工程の文字から `legend.phases`） | 成果物の関連の図 |
| `feeds` | この文書の内容を引き継ぐ次の文書 `[{to: DOC-R02, what: 何を引き継ぐか}]` | 関連の図の矢印・「この文書の位置づけ」 |
| `feeds` の行の `late: true` | 関連の図の並びを了承した後に足す線に付ける。図には引くが、箱の並びを決める計算には入れない | 関連の図の矢印 |
| `map: false` | 関連の図に出さない（`map_with: DOC-…` を書けば、その文書の箱に含めて数に入れる） | — |
| `map_area` | 関連の図の縦の分野の名前（無ければ `legend.map_areas`、それも無ければ道具の既定） | 関連の図の縦の帯 |
| `map_keep` | true なら、関連の図で箱をまとめるときもほかの箱に含めない（発注元がよく見る文書） | 関連の図の箱 |
| `map_names` | true なら、図の箱に含む文書の名前の表をスライドに載せる（成果物の全体を説明する資料だけに付ける） | 「図の箱に含む文書」の枚・ほかの資料の凡例の案内 |
| parts の `lead` | 章の冒頭の 1〜3 文（何を言うか・どう読むか） | HTML の各章の先頭 |

無いと spec_check が警告する（E1 目的・読む人 / E2 章の冒頭の文 / E3 `feeds` の行き先が目録に無い）。

案件の入力の文書（RFP など）は `project.yaml` の `inputs` に書く: `{id: RFP, label: RFP, name: 提案依頼書の題, file: 原本の source.file と同じパス, feeds: [{to: DOC-X03, what: …}]}`。根拠は `label` と節（「RFP §1.3」）で出し、`label` が何を指すかは各文書の「この文書について」に出る。

## deliverable-definitions.yaml（成果物定義書の記載の定義。`docs/00-project/`。任意）

成果物定義書（DOC-X04）は、成果物の章に何を書くか（記載項目）と、どこまでをどの単位で書くか（範囲と粒度）を発注元と合意する文書。汎用版の既定は
`templates/standards/deliverable-definitions.yaml`。案件で変える分だけをこのファイルに書く（同じ成果物の同じ章は書いた項目を差し替え、目録に無い章は
`name` だけで足す）。道具や原本の名前・社内の事情は書かない。図や表の形ではなく中身を書く。

```yaml
documents:
  - id: DOC-R01                # 目録の成果物の ID
    grain: 業務要件は 1 件ごと   # 成果物の作成の単位（任意）
    short_purpose: 業務の変え方の認識を合わせる。   # 一覧の表に出す目的の要点（任意。22 字まで。purpose を差し替えるときは併せて書く）
    parts:
      - part: "1"              # 目録の章の番号。足す章は part を書かず name だけにする
        items: [業務の目的と背景, 対象の範囲と対象外の範囲]   # 記載項目
        scope: この案件で変える業務の全体                      # 範囲と粒度
```

- spec_check の N4: 目録に無い成果物・章・形の違いはエラー、定義書に載る成果物の章に定義が無ければ警告

## 図のための項目（任意。`tools/diagrams.py` が使う）

図は表の内容を見やすくする層で、図だけにある情報は作らない。ステークホルダーの関係図は体制図と同じ配置（左に発注元、右に開発側の 2 つの側。上から決める人・窓口と PM・担当。社外の関係者〔発注元の取引先・関係する外部〕は 2 つの側の外の帯〔下〕に置く。並べ方は `tools/org_layout.py`）で、組織の上下は配置で示す。会議は線にせず出る人の箱に会議の番号の札、線はやり取りだけ（同じ組は 1 本にまとめて札にやり取りの番号、ある側の全員へは側の枠へ 1 本）（2026-12-20 オーナー指摘 100）。下の項目は**無くても図は描ける**（推して足さず、無いことを図の注記に出す）。足すと図が詳しくなる。

```yaml
# stakeholders.yaml
items:
  - id: SH-07
    side: 発注元                     # 発注元 / 開発側 / 発注元の取引先 / 関係する外部。体制図・関係図の左右はこれだけで決める（無ければ推さず、検査 PK7 が知らせる）
    level: 決める人                  # 決める人 / 窓口と PM / 担当（体制図・関係図の段。上から）。無ければ役割から推す（経営・決裁・役員・ステアリング → 決める人、PM・窓口 → 窓口と PM、それ以外 → 担当。前の名前の 決裁・窓口・PM・実務 も受ける）
    influence: 高                    # 高 / 中 / 低。影響力 × 関心の地図（influence）に要る。無い SH は地図に置かない
    interest: 中                     # 高 / 中 / 低
    reports_to: SH-06                # 参画者一覧（Excel）の「報告する先」の列に出す。体制図の線には使わない（体制図は組の単位で、PJ 計画の体制と段の順につなぐ）
meetings:
  - id: MT-01                        # 任意（ID の種類 MT の追加は検査側の対応が要る）
    name: ステアリング会議
communication:
  - id: CM-01                        # 任意（ID の種類 CM）
    what: 問合せ一覧の送付と回答

# business-requirements.yaml の processes（業務フロー）
processes:
  - id: BP-01
    flow:                            # 手順の並び。無ければ BR の system_scope を BR の順に並べる
      - step: 注文を受ける            # 図の箱と詳細の表の「作業」。番号は並びの順（表の No と同じ）
        by: SH-02                    # SH の ID / システム / TBD / 人（範囲の外）
        kind: 作業                   # 作業 / 判断 / 帳票 / 連携。判断はひし形で描く
        system: [倉庫管理のシステム]  # やり取りする外部のシステム（外部のレーンに描く）
        input: [注文書（FAX）]
        output: [受注票]              # 帳票は FN の ID か名前
        fn: [FN-001]                 # この手順を受け持つ機能
        rule: [BR-001]               # 業務ルール（BR の ID か文）
        branch: [与信を超えたら承認へ] # 例外・分岐
        inquiry: [INQ-028]
        ref: BR-001                  # この手順の元の行
```

- `flow` があると、詳細の表（`flow_table`）の入力・出力・機能・業務ルール・例外・問合せは**手順ごと**の値になる。無いときは BR（とその BR を指す FN）の単位でまとめ、同じ BR の手順を表の中でまとめる（手順ごとに推して割り振らない）
- 技術のアイコン: `architecture.yaml` の `choice`・`name` と `tech-stack.yaml` の `choice`・`name` に書いた技術の名前を `templates/icons/icons.yaml` の名前・別名と照らして描く。対応の無い名前は図の注記に出る（足すときは `templates/icons/NOTICE.md` の条件を確かめる）

### 図の中の短い名前（`label`。2026-12-19 追記）

図の中の文字は「…」で切らない。箱は全文が折り返して入る高さまで伸びる。長い文の行には、図に出す**短い名前** `label` を足せる（任意）。

- `label` は 20 字まで。全文は元の項目（`step`・`role`・`text` 等）にそのまま残す。図は `label` があればそれを、無ければ全文を出す。図の `<title>`（マウスを載せると出る）には常に全文
- 箱になる行ならどれにも付けられる: 業務フローの手順（`flow` の各手順）・BR・AR・SH・会議（`meetings`）・やり取り（`communication`）・RK・WBS（`schedule`）・成果物（`deliverables`）・RFP 項目・スコープの項目（`in_scope`・`out_of_scope`・Q）
- `label` が無く、全文が箱の幅で 4 行を超えると、図の下に「短い名前（label）が無い長い文: ID …」と出る（図は全文のまま描く）
- spec_check で見る条件（検査は別の担当）: `label` が 20 字を超える → 警告。`label` が無く、次の項目が 40 字を超える → 情報（図の注記と同じことを表で知らせる）: 手順の `step`、AR の `name`・`choice`、SH の `role`、会議の `name`、やり取りの `what`、RK の `text`、WBS の `task`、RFP の `text`、スコープの `item`・`question`

```yaml
- id: SH-19
  role: 与信の限度を超えた受注を承認する役割
  label: 与信の承認者
```

### 業務フローの `flow`（開始・終了・分岐・誰が何で。2026-12-19 追記。上の `flow` の書き方を広げたもの）

業務フローの図（スイムレーン）は、開始と終了の端子、判断のひし形、分岐の条件、差し戻し、レーン（どこの誰）、手段（何で）を `flow` から描く。`flow` が無い業務は、BR の `system_scope` を並べ、「開始（きっかけ不明）」「終了（結果不明）」を付けて描く（分岐は推さない。図の下に「biz-analyst が flow を書くと出る」と出る）。

```yaml
processes:
  - id: BP-01
    trigger: 医療機関が注文する（電話・FAX・Web・EDI）     # 開始の端子に出る
    outcomes:                                              # 終了（複数可: 正常の終了・取り消し・差し戻しで終わる等）
      - {id: OC-1, result: 受注が確定する}
      - {id: OC-2, result: 受注を断る}
    flow:
      - id: BP-01-S01                # 手順の ID（BP-NN-SNN）。図の箱・表の行のアンカー（#id-BP-01-S01）になる
        kind: start                  # start / task / decision / system / document / external / end
        actor: SH-08                 # 誰が: SH の ID（人）・AR の ID（新しいシステム。外部 IF の AR は外部のシステム）・外部のシステムの名前
      - id: BP-01-S04
        kind: task
        actor: SH-02
        means: screen                # 何で: manual / screen / auto / external / paper / phone / fax / email
        fn: FN-001                   # screen・auto のときは必須（画面・処理の機能）
        screen: [SC-01]              # 任意。システム化業務フローで使う画面（SC の ID）。fn からたどれないときだけ。[] は画面を使わない
        data: [CE-001]               # 任意。使うデータ（CE の ID か、データモデルの名前。無い名前はエラー）。fn からたどれないときだけ。[] はデータを使わない
        step: 注文を受注として画面から登録する
        next: S08                    # 次の手順（無ければ並びの次）。outcomes の ID も書ける
      - id: BP-01-S11
        kind: decision               # ひし形。step は問い（「〜か」）
        actor: AR-05
        step: 与信の限度を超えるか
        branch:                      # 出ていく矢印ごとに条件（when）と行き先（to）
          - {when: 超えない, to: S15}
          - {when: 超える, to: S12}
      - id: BP-01-S12
        kind: decision
        actor: SH-19
        step: 超えた受注を承認するか
        branch: [{when: 承認する, to: S15}, {when: 差し戻す, to: S04}, {when: 承認しない, to: OC-2}]   # 前の手順へ戻す（差し戻し）も書ける
      - {id: BP-01-S14, kind: end, outcome: OC-2}   # 終了の端子（outcome の result を出す）。actor が無ければ前の手順のレーンに置く
```

- レーンは `actor` から作り、上から 社外の人 → 社内の人 → 新しいシステム → 外部のシステム → 未定 の順に並べる（社外と社内の境は太線）。レーンの見出しは組織（SH の `org`・`dept`）と役割の 2 行と、種類の印
- 人が画面を操作する手順は人のレーンに置き、`means: screen` と `fn` を書く（箱の下に「画面 FN-001」と出る）。システムのレーンには自動の処理（`means: auto`）だけを置く
- `actor` の無い手順は「未定」のレーンに置き、図の下に数を出す
- **`actor` は RFP に書いてあればそこから取る**（オーナー指示 2026-12-19）。RFP 項目一覧（`rfp-items.yaml`）の項目に、書かれた担当 `who`・手段 `means` を写しておき、手順には出典 `source: [RFP-NNN]` を付ける。RFP にも議事録・回答にも無い担当は推さず `TBD`（問合せの候補）。外部のシステムは ID が無ければ RFP の名前のまま書いてよい（オーナー了承 2026-12-19）
- 前の書き方（`by`・`kind: 作業/判断/帳票/連携`・文の `branch`）も読める（`by` は `actor` の代わり。文の `branch` は表の「例外・分岐・次」に出るが、図の矢印にはならない）
- spec_check で見る条件（検査は別の担当）: `decision` の `branch` が 2 本未満 → エラー。`start` から辿れない手順がある → エラー。`end`（outcomes）へ辿り着けない手順がある → エラー。`next`・`branch.to` の行き先が無い → エラー。`means` が screen・auto なのに `fn` が無い → エラー。`actor` が SH・AR に無い（外部のシステムの名前でもない）→ 警告。`flow` があるのに `trigger`・`outcomes` が無い → 警告

### システム化業務フロー（誰が・どのシステムを使うか。2026-12-24 追記）

システム要件定義書 1.1 章（業務の全体。1 業務 1 段）と、業務ごとの基本設計書のシート（手順の粒度）は、`flow` から描く（`tools/system_flow.py`）。列は担当（`actor`）と、作るシステム（`overview.system` の名前。無ければ「この案件で作るシステム」）・外部のシステムや相手（業務の流れに出るシステムと、機能要件の外部IFの相手）。相手の分からない外部IFは描かずに図の注に名前を出し、向きの記載が無いものは矢じりを付けない。担当は名前の列を隠さず、業務ごとの図では、関わる業務と使うシステムが同じ担当だけをまとめる（全体の図は、同じ本部の担当を 1 列にまとめる）。手順の使う画面・機能・データは、手順の `fn` から画面の `functions`（基本設計は画面一覧の `fn`）と、データモデル（基本設計は CRUD）の `fn` をたどって決める。たどって決まらない・違うときだけ、手順に書く。

手順に書くのは `screen: [SC-NN]`・`data: [CE-NN かデータの名前]`（上の `flow` の例）。

- 業務に `on_overview: false` を書いた業務は、1.1 章の全体の図に出さない（業務全体図と同じ鍵。理由は `on_overview_note` に書くと図の注に出る）。業務をまとめただけの業務（全体のつなぎ）にも書く
- 業務の間の矢印は業務の `next_process`

### AR の形（`kind`。2026-12-19 追記）

アーキテクチャ全体図・外部 IF の関係図・業務フローは、要素の種類ごとに形を描き分ける。形の語彙は `templates/icons/shapes.yaml` の 1 か所にあり、スライドの生成もこの名前を使う。

```yaml
# architecture.yaml
items:
  - id: AR-07
    kind: db        # user / user_ext / screen / app / api / batch / db / storage / queue / document / external / auth / monitor / network
```

- `kind` が無いときは、層（`layer`）と文から推して描き、図の下に「形（kind）は推定」と ID を出す
- 形: 画面は窓の枠、API は端子の印、バッチは二重の枠と歯車、DB は円筒、保管はフォルダ、キューは横の円筒、文書は波の下端（複数は重ね）、外部のシステムは両端の二重の縦線、認証・監視・ネットワークは鍵・目盛り・網の印

### 費用（`costs`。クラウド利用料など。2026-12-19 追記）

`estimate.yaml` は開発の工数（`items` の ES）に加えて、費用の行（`costs` の CT）を持てる。見積の図は (a) 開発の工数、(b) 費用（初期と月額を分け、環境ごとに分類の積み上げ）、(c) 年数での総額（初期 + 開発 + 月額 × 12 × 年）を描く。`costs` が無いと図の下に「クラウド利用料などの費用が原本に無い（estimator が costs を書くと出る）」と出る。

```yaml
# estimate.yaml
method:
  day_rate: 60000                     # 任意。1 人日の単価（円・税抜）。あれば総額に開発の金額を入れる。無ければ総額に入れない。
                                      # PJ 計画書の見積の枚の単価もこれ（無ければ単金 rates が 1 つの単価にそろうときだけ人月 ÷ days_per_month。決まらなければ「単価が未定」）
cost_basis:
  currency: 円（税抜）
  fx: {usd_jpy: 155.0, as_of: 2026-12-19, source: "（為替の出どころ）"}   # ドル建ての料金を円にした率と日付
  years: 5                            # 総額の年数（既定 5）
  assumptions: ["本番は 24 時間 365 日動かす", "検証は平日の日中だけ動かす"]
costs:
  - id: CT-01
    category: クラウド利用料           # クラウド利用料 / SaaS/ライセンス / 保守運用 / 回線/通信 / その他
    item: AWS ECS（Fargate）           # 例: AWS の ECS・RDS・S3・データ転送、Vercel、Neon、監視のサービス
    env: 本番                          # 本番 / 検証 / 開発 / PoC
    kind: 月額                         # 初期（一度だけ）/ 月額 / 年額（図では 12 で割って月額にそろえる）
    unit_price: 9000                   # 円・税抜
    quantity: 2
    unit: タスク                       # 月・GB・ユーザー・台 等
    amount: 18000                      # 円・税抜。unit_price × quantity
    basis: "AWS Pricing Calculator の共有 URL（2026-12-19 取得）。前提: 0.5 vCPU・1 GB を 2 つ、24 時間"   # 試算の根拠
    status: 仮                         # 仮 / 確定
    ar: [AR-05]                        # 関係する AR
    inquiry: []                        # 決まっていないなら INQ
```

- 金額は円・税抜で書く。ドル建ての料金は `cost_basis.fx` の率で円にし、率と日付を書く。仮の値は `status: 仮`（図では橙の破線で囲む）
- 金額の無い行（`amount: TBD`）は足さずに、図の下に ID を出す
- spec_check で見る条件（検査は別の担当）: 月額・年額の行に `basis` が無い → 警告。`amount` ≠ `unit_price` × `quantity` → エラー。`status: 仮` の行が残ったまま承認のタグを打つ → 警告（フェーズゲートの版ではエラー）。ドル建ての `basis` があるのに `cost_basis.fx` が無い → 警告

### 業務の区分（`phases` / `phase`）と業務どうしのつながり（`order` / `next_process`）

業務フローの図の上に「何の業務をしているか」（見積・受注・与信・出荷 …）を横軸の帯で出すための項目。図（diagrams.py）・パワポ（render_slides.py）で同じ名前を使う。

```yaml
processes:
  - id: BP-01
    name: 受注
    order: 1                      # 任意。業務の全体の流れで左から並べる順。無ければ processes の並び順
    next_process: [BP-02]         # 任意。この業務の次の業務。無ければ全体の流れでは並び順で置き「つながりは原本に無い」と注記
    phases:                       # 任意。並び順 = 左から右
      - {id: PH-01, name: 受注}
      - {id: PH-02, name: 与信}
      - {id: PH-03, name: 出荷}
    flow:
      - {id: BP-01-S01, phase: PH-01, kind: start, actor: SH-08}
      - {id: BP-01-S02, kind: task, actor: SH-02, step: …}        # phase が無い手順は直前の手順の区分を受け継ぐ
      - {id: BP-01-S03, phase: 与信, kind: system, actor: AR-05, step: …}   # ID のかわりに名前でもよい
```

| 項目 | 型 | 決まり |
|---|---|---|
| `phases[].id` | `PH-NN` | 業務の中で一意 |
| `phases[].name` | 文字列 | 帯に出す名前（短く。20 字まで） |
| `flow[].phase` | `PH-NN` か `phases[].name` | 無ければ直前の手順の区分。最初の手順に無ければ先頭の区分 |
| `order` | 数 | 業務の全体の流れの並び順。無い業務は order のある業務の後ろに processes の順で並ぶ |
| `next_process` | `BP-NN` の配列 | processes にある ID だけ。全体の流れで実線の矢印になる |

描き方:
- 業務フローの図では、同じ区分の手順を左右に続けて置く（区分の順に並べ替え、区分の中は書いた順）。区分の境に縦の点線。帯の色は区分ごとに交互に薄く。
- `phases` が無い業務は、帯に業務の名前（`BP-NN 名前`）を 1 つだけ出し、図の下に「業務の区分（phases）は原本に無い」と注記する。
- 手順の表にも「業務の区分」の列を足す（値は図の帯と同じ）。
- 業務の全体の流れは図の種類 `process_map`（または swimlane の `of: all`）。業務を左から並べ、行は各業務の手順の担当、セルは「N 手順」で `#id-BP-NN` へリンクする。置き場所の目安は DOC-R01 の 3 章の冒頭。

spec_check に足す条件（案）:
- `flow[].phase` が `phases` の `id` にも `name` にも無い → error
- `phases[].id` が業務の中で重なる → error
- `next_process` が processes に無い ID を指す → error
- `phases` があるのに最初の手順に `phase` が無い → warn（先頭の区分として扱う）

### 業務全体図（`overview`・`places`・`on_overview`）

DOC-R01 の 3 章の最初の図。業務の順ではなく、**誰が・どこで・何を・どのシステムで**行い、誰と何をやり取りするかを 1 枚で俯瞰する（`business_overview`。HTML とスライド。組み立ては `tools/business_overview.py`）。作るシステムの枠に業務（`processes`）の箱、左に社外の組織、右に外のシステム、破線が範囲。

図の元は原本から組み立てる。**書き足すのは、ほかの原本から分からないことだけ**:

| 図に出すもの | 元 |
|---|---|
| 業務の箱 | `processes`（`order` の順） |
| 担当 | 手順の `actor` のうち社内の人（ステークホルダーの呼び名） |
| 拠点 | 担当のステークホルダーの `location`（括弧書きは落とす）。違うときは業務の `places` |
| 社外の組織 | 手順の担当のうち社外の人（`side` が発注元の取引先・関係する外部）。`org`、無ければ `dept` でまとめる |
| 外のシステム | 手順の担当のシステムと、機能要件の外部IF（`br` の業務につなぐ）。相手は `counterpart`、無ければ名前の「{相手}からの／への／との」か末尾の括弧（「出荷指示連携（倉庫管理システム）」。システム・銀行などの形か `parties` の名前のとき）。向きは `direction`（in・out・both）か名前の「からの／への／との」。空白と「の」の有無だけ違う名前は 1 つにする |
| やり取り（渡すもの） | 外部IF の名前から相手と末尾の「連携」「取込」などを落としたもの（「入金明細取込・消込」→「入金明細」）と `overview.links` の `what`（名前の決まり T4 が当たる） |
| 業務と業務のつながり | `next_process` と `overview.links` |

```yaml
overview:
  system: 販売管理システム          # 作るシステムの呼び名。無ければ「この案件で作るシステム」
  parties:                          # 任意。ステークホルダーにいない相手（外部IF の相手が組織のときもここに書く）
    - {name: 銀行, kind: org}       # kind: org / system
  links:
    - {from: SH-08, to: BP-01, what: 注文, by: fax}          # 端は BP・SH（その組織になる）・AR・parties か外のシステムの名前
    - {from: BP-05, to: SH-10, what: 請求書, by: paper}      # by: data / paper / phone / fax / email / goods（札の印）
processes:
  - id: BP-02
    places: [物流センター]           # 任意。担当の location と違うとき・担当がシステムだけのとき
  - id: BP-08
    on_overview: false               # 任意。日々の業務でないもの（移行など）は全体図に描かない
    on_overview_note: 移行の作業で、日々の業務ではない
```

決まり:
- 社外の人・外のシステムが手順にいるのに、何を渡すかがどこにも無いものは、矢じりの無い破線（凡例「渡すもの未記載」）と「記載が無い」の注記になる。`links` に `what` を書く（分からなければ問合せの候補にし、推して書かない）
- 向きの書いていない外部IF は、推して双方向に描かない。矢じりの無い線（凡例「向き未記載」）になる
- 図に要る項目（呼び名・相手・向き・渡すもの・端の名前）が原本に無いものは、HTML は図の下の注記、スライドは下の帯の「未確認」（長ければ件数と付録の表）に出し、`spec_check.py` が BO1（警告）で知らせる
- システム化業務フロー（DOC-R02）は業務の全体を 1 枚にする（1 段が 1 業務。列は社外の利用者・社内の部署・画面・機能・データと帳票・外部のシステム。同じ本部の担当は 1 列にまとめる）。名前は全部出し、字は 9pt より小さくしない。1 枚に入らない案件は 2 枚に分ける。画面の操作と登録するテーブルは書かない（業務ごとの基本設計書）。業務が抜ける・1 つの業務の段が 1 枚に入らないときは `spec_check.py` が SF1（警告）で知らせる
- 推した値を書かない。手段（`by`）のように根拠が 1 つに決まらないものは省く。書き足した行には、根拠の ID を行末に注記する
- スライドは 1 枚で書く。引けない線・札は図の下に並べ、それだけでは分けない。下限の字でも箱が高さに入らないときだけ、業務を並びの順に 2 枚、3 枚… に分け、別の枚の業務は名前だけの破線の箱で残す。字は 10pt（`style.yaml` の下限）を割らない
- 図と対の表（業務 → 担当・拠点・使うシステム・やり取りの相手）は、HTML は図の直後、スライドは付録

### 大日程（`master_schedule`。2026-12-19 追記）

PJ 計画書の 1 部の先頭に置く、フェーズ単位の日程。列は 1 か月ごと、行はフェーズで、期間を**矢羽根**（右向きの五角形）で描く。HTML の図（図の種類 `master_schedule`）・PowerPoint の型（`master_schedule`）・Word と Excel の表（月の列に網と矢羽根の印）の 3 つで同じものを出す。

- `start`・`end` は月（YYYY-MM）。日まで決まっていても月で書く（大日程は月の粒度）。決まっていなければ `TBD` と、止めている問合せ・未決
- `master_schedule` が無いときは、WBS（`schedule`）の一番上の階層（`wbs` が `"1"` `"2"` のような 1 段の行）をフェーズとみなし、その下の行の `start`・`end` の最小と最大の月で描く（図の下に「大日程は WBS から作った」と出す）
- 設計と実装を重ねるときは、部分の凍結（feature ごとの `spec/vN`。HARNESS の人のフェーズゲート 2）を WBS とマイルストーンに置く。
- フェーズゲート（`gate`）は矢羽根の右端に札で出す（例 `req/v1 要件の承認`）。`milestones` は月の列に◆と名前
- 今月の列には縦の線（作った日の月）
- spec_check で見る条件: `start` が `end` より後 → エラー。フェーズの `wbs` が `schedule` に無い → エラー。`from`〜`to` の外にはみ出すフェーズ → 警告。`TBD` のフェーズに問合せ・未決が無い → 警告

## 人が手で直した文書の取り込み（`/doc-import`。2026-12-20 追記）

人が PowerPoint・Excel・HTML・Word で直した文書を `deliverables/_incoming/` に置くと、`tools/doc_import.py` が直しを原本の YAML の項目に戻す（作り直すと関連する文書の全部に出る）。原本の形はこの章のとおりのままでよい。取り込みが効くかは、原本の書き方で次のように変わる。

- **値の文字がそのまま文書に出る項目**（`name`・`label`・`description`・`question`・`trigger`・`result` など、文字の値と、その並び）は取り込める。人の ID（`SH-NN`）を呼び名で見せた所・文の中の ID を名前で見せた所は、呼び名・名前の元の項目（stakeholders の `role`、各行の `label`・`name`）に戻す。ID のままの原本の値は書き換えない
- **`id` は文書の上で書き換えても取り込まない**（つなぎが切れる）。ID を変えるときは原本で直し、参照している行も直す
- 同じ行で **`name` と `label` が同じ文字**だと、見出しの無い所（スライドの図形）の直しはどちらの項目か決まらず「候補が複数」になる（表の列の見出しがあれば見出しで決まる）。`label` は図に出す短い名前なので、`name` と同じなら書かなくてよい
- 取り込めない差（一覧に出る）: 行・図形・枚を足した・消した、生成器が数えた数（「機能 12 件」・手順の数）、複数の項目にまたがる直し、図（SVG）の中の文字、生成器が組み立てた文（「〜を通す」の言い回し）。原本の YAML を直すか `/doc-talk` で直す
- 書き戻しは値の文字の範囲だけを置き換える（コメント・並び・`{…}` の書き方・引用符・`|` の複数行は残る）。誰が直したかは原本に書かず、`deliverables/_incoming/done/{日時}/plan.md`（文書のプロパティの最終更新者か `--by`）と PR の本文に残す

### 議事録と問合せの回答の取込（`/doc-import` の `minutes/`・`inquiries/`。2026-12-20 追記）

要件定義の PR がマージされた後に届いた議事録・問合せの回答は、`deliverables/_incoming/minutes/`（.md・.txt・.docx・.pdf）と `deliverables/_incoming/inquiries/`（客先が回答を書いて返した問合せ一覧の Excel）に置き、`tools/intake.py` で取り込む。原本に書くのは次だけで、**要件の項目は書き換えない**（回答・発言とのつながりを示せる項目を「影響の候補」として案に出し、直すのは人・/doc-talk・担当のチーム）。

| 入るもの | 原本 | 書き方 |
|---|---|---|
| 問合せの回答 | `shared/inquiries.yaml` | 回答した行の `answer`（`source`・`text`・`answered_on`・`by`）と `status: 回答済`。行は INQ 番号で対応づける（議事録は INQ 番号か「問いの名前」） |
| 新しい問い | `shared/candidates/intake.yaml`（`C-TK-NN`）→ merge で INQ | 回答の中の問い（「？」）・客先が Excel に足した行・議事録の要望。`source` に入力の整理の行 |
| 決まったこと | `00-project/decisions.yaml` | `decided_on` は開催日、`decided_by` は会議体の名前（会議体の一覧の `meetings` の名前に当てる）、`basis` に入力の整理の行と問合せ、`affects` は文が ID で名指しした項目だけ |
| 宿題・課題 | `04-plan/risks.yaml`（`kind: 課題`、課題管理簿に出る） | `owner`（「担当: 」）・`due`（「期限: 」）・`status: 未着手`・`source` に入力の整理の行 |
| 発言の記録 | `00-input/intake.yaml` | `kind`（回答・要望・決定・課題）・発言の文・`source: [{file: done/ の議事録, loc: "N 行目"}]`・`to`（行き先の INQ・DC・IS） |

### 詳細な WBS（`wbs`。2026-12-20 追記）

WBS の Excel（DOC-P02。自前の様式。`tools/wbs_sheet.py`）の原本。PJ 計画書（DOC-P01）は大日程（`schedule` の上の段と `master_schedule`）までを出し、`wbs` は出さない（目録の `skip_keys`）。`wbs.items` が無ければ DOC-P02 は作らない（成果物一覧では未着手）。

段（2026-12-22 オーナー決定）:

| 段 | 中身 | 原本 | 日付・状況 | 行の背景 |
|---|---|---|---|---|
| L1 | フェーズ | `schedule` の一番上の段 | L6 のまとめ | 一番濃い |
| L2 | 領域（アプリ・インフラ・共通） | 行の `area` | 空欄 | 薄い |
| L3 | 作業範囲 | 行の `scope` | 空欄 | さらに薄い |
| L4 | タスク | 行の `task` | 空欄 | 一番薄い |
| L5 | 成果物（文書 ID・章の範囲・ファイル） | 行の `deliverable`・`doc`・`parts` | 空欄 | L4 と同じ |
| L6 | 作業の段 | 行の `steps`（無ければ `wbs.steps`） | 持つ | L4 と同じ |

L5 の文書の行は、文書の目録（`documents.yaml`）の ID と章の番号（`parts`）で書く。Excel は「DOC-R01 業務要件定義書（1〜3 章）」のように出し、章の名前とファイルの置き場所をセルのコメントに、文書 ID・章・ファイルを別紙「WBS 番号の一覧」の列に出す。`doc`・`parts` を書かない行は、`key` が `{工程}:{文書 ID}#{章の範囲}`（例 `req:DOC-R01#1-3`）ならそこから、そうでなければ `deliverable`（文書 ID・目録の名前・「名前（章か対象）」）から引く。どれにも当たらない行は文書でない成果物として `deliverable` をそのまま出す。前の形の原本は書き直さずに読める。

`schedule` との分担（二重に持たない）:

- `schedule` は大日程。**一番上の段**（`wbs: "1"` `"2"` …）が WBS の **L1 フェーズ**になり、Excel のシートはこの段ごとに分かれる
- **L1 はフェーズの原本（目録 `docs/documents.yaml` の `legend.phases`）の単位と順で切る**（2026-12-25 オーナー「フェーズ準拠で分けてほしい」）。原本の順は 提案・プロジェクト計画・要件定義・基本設計・詳細設計・実装・内部結合テスト・外部結合テスト・総合テスト・受入テスト・移行・運用保守。単体テストは実装と一緒に 1 つの L1（「実装と単体テスト」。デジタル庁 DS-120 の工程の例と同じ）。「設計」「テスト」「結合テスト」のように原本の複数のフェーズを束ねた L1 は spec_check が W12 で知らせる。`uv run python tools/wbs_plan.py phases` で切り直しの案、`--write` で `schedule`・`wbs.items` の `phase`・`after`・`master_schedule`・全体テスト計画の `levels`・見積の `wbs` と `contracts` の番号を一緒に直す（束ねた行の下の行は名前で振り分け、引けない行は候補の最初・ゲートは候補の最後に置いて知らせる。`--assign 3.1=詳細設計` で決め直す）。プロジェクト管理のように原本に無い L1 はそのまま
- 内部結合テストは作るシステムの中で完結する結合（機能どうし・業務のまとまりの間）、外部結合テストはシステムの外（他のシステム・外部のサービス）との連携、総合テストは業務のシナリオに近い形で全体を通すテスト（オーナー 2026-12-25）。受入テストは発注元が行い、開発側は環境とデータの準備・操作の説明・問合せへの回答・不具合の修正で支える（IPA 共通フレーム 2013 の受入れ支援、DS-120 の受入テスト）
- 細かい作業（L2〜L6）は `wbs.items` にだけ書く。同じフェーズの作業を `schedule` の下の段（`"2.1"` など）にも書くと spec_check が W2 で警告する（PJ 計画書の WBS は大日程だけにする。2026-12-20 オーナー指摘）
- 公的な様式の WBS（DOC-P02-DS）は今までどおり `schedule` から作る
- `estimate.yaml` の `wbs` は `schedule` の番号を指す（変えない）

```yaml
# plan.yaml
wbs:
  steps: [作成, 内部レビュー, 内部指摘の修正, 客先レビュー, 客先指摘の修正]   # 任意。L6 の既定の並び（省略時もこの 5 つ）
  split: {作成: 5, 内部レビュー: 1, 内部指摘の修正: 1, 客先レビュー: 2, 客先指摘の修正: 1}   # 任意。L6 に割り振る期間の比
  reviewer: SH-17                    # 任意。内部レビューの担当の既定（行の reviewer が勝つ）
  approver: SH-06                    # 任意。客先レビューの担当の既定（行の approver が勝つ）
  delay_days: 暦日                   # 任意。遅延の数え方（暦日・営業日。既定は暦日）。Excel の「休日」のシートでも切り替えられる
  holidays: [{date: 2027-04-29, name: 昭和の日}]   # 任意。営業日で数えるときに除く休日と、線表の網（土日は常に除く）
  from: 2027-03-01                   # 任意。集計の累計の最初の日（無ければ日付の最小の月の初め）。フェーズのシートの線表はそのフェーズの日付だけ
  to: 2028-04-30                     # 任意。集計の累計の最後の日（無ければ日付の最大の月の終わり）
  items:                             # 1 行 = 1 つの成果物（L5）
    - phase: "2"                     # L1: schedule の一番上の段の番号（か名前）
      area: 共通                     # 領域: アプリ・インフラ・共通（一覧 wbs_area）
      scope: 共通                    # L3 作業範囲: 機能の単位（受注・出荷…）。要件定義では「共通」が多い
      task: システム要件定義書の作成 # L4 タスク
      deliverable: DOC-R02           # L5 成果物: 名前か成果物 ID（ID なら目録の名前で出す）
      parts: "2-3"                   # 任意。章の範囲（「3」「1-3」「1・4」）。目録の parts の番号
      doc: DOC-R02                   # 任意。成果物の文書の ID（deliverable が目録の名前や ID なら書かなくてよい）
      note: ""                       # 任意。行のメモ（Excel の L5 のセルのコメントに出る。wbs_plan は観点の問いの文をここに書く）
      by: SH-17                      # チーム（作成と指摘の修正）。SH の ID か名前（Excel の「チーム」の列。ID は短い呼び名 label で出す）
      person: 佐藤                   # 任意。担当者（個人名）。作成と指摘の修正の作業に入る（作業の辞書の person が勝つ。レビューの作業は書いたときだけ）
      reviewer: SH-19                # 任意（無ければ wbs.reviewer）
      start: 2027-04-05              # 予定（L6 を自動で割り振る範囲）
      end: 2027-05-21
      key: req:DOC-R02               # 任意。行の ID（after で指すため。wbs_plan が作った行は「impl:FN-001」の形で持つ）
      after: [req:DOC-R01, "2.1"]    # 任意。先に終わっていないと始められない行（wbs.items の key か schedule の WBS 番号）
      not_after: []                  # 任意。原本から導いた先行のうち、並行で始めてよいものを外す（key か WBS 番号）
      # steps を書かなければ、wbs.steps の 5 つを start〜end に split の比で前から割り振る
    - {phase: "2", area: 共通, scope: 共通, task: 会議体の運営, deliverable: 議事録, by: SH-16, start: 2027-03-08, end: 2027-05-28,
       steps: [], actual_start: 2027-03-08}   # steps: [] は L6 に分けない（Excel では L6 が「一括」の 1 行。この行で予実を持つ）
    - phase: "2"
      area: アプリ
      scope: 受注
      task: 受注の業務要件の作成
      deliverable: 業務要件定義書（受注）
      doc: DOC-R01
      parts: "3"                     # Excel は「DOC-R01 業務要件定義書 3 章（受注）」
      by: SH-17
      start: 2027-03-15
      end: 2027-05-21
      steps:                         # 書けばこの並び。文字だけの行は既定の担当と割り振り。辞書で日付・実績・担当を上書き
        - {step: 作成, actual_start: 2027-03-15, actual_end: 2027-04-23}
        - 内部レビュー
        - 内部指摘の修正
        - 客先レビュー
        - 客先指摘の修正
        - 客先レビュー（2 回目）       # 2 回目のレビューは行を足す（名前の頭が同じなら同じ比・同じ担当の役）
        - 客先指摘の修正（2 回目）
```

- 担当の役: 名前に「レビュー」を含む作業は `reviewer`、「客先」と「レビュー」を含む作業は `approver`、それ以外は `by`。作業の辞書に `by` を書けばそれが勝つ
- Excel の担当は「チーム」（`by`・`reviewer`・`approver`）と「担当者」（`person`。個人名）の 2 列（2026-12-20 オーナー指摘）。集計はチーム別と担当者別に数える
- チームと担当者は別紙「チームと担当者」（隠さない。人が見て直す）の一覧で持ち、フェーズのシートの 2 列はその一覧から選ぶ入力規則（一覧に無い値は入れられない。2026-12-20 オーナー指摘 109）。一覧は原本から作る: チーム = WBS のチームの列に出る値と、PJ の体制（`team` の `who`）の関係者（SH の ID。短い呼び名と元の呼び名）、担当者 = WBS の担当者の列の値と体制の `who` の個人（所属のチームを並べる）。原本の値は必ず一覧に入るので、一覧に無い値の検査は無い。一覧は値の数で伸び縮みする名前つき範囲（`L_wbs_team`・`L_wbs_person`）で、一覧のすぐ下に間を空けずに足せば選べる値に出る。決まった一覧（状況・領域・遅延の数え方。`docs/lists.yaml`）は隠したシート「リスト」のまま
- チームが無く担当者（`person`）だけの作業は、PJ の体制（`plan.yaml` の `team: [{role, who}]`）で担当者を `who` に持つ最初の行の `role` をチームにする。それでも決まらなければ空にし、spec_check が W2 で警告する
- Excel のフェーズのシートは L1 の列から始まる。WBS 番号（目次と同じ形: L1 = 大日程の番号「2」、L2「2-1」、L3「2-1-1」…と段の数だけつなぐ）は表に置かず、別紙「WBS 番号の一覧」に 1 行 1 件（WBS 番号・段・L1〜L6 の名前・文書 ID・章・ファイル・チーム・担当者・シート・元の順）で出す（2026-12-20 オーナー指摘 106）。フェーズのシートの行とは「シート」と「元の順」でつながる
- 行と列のグループ（＋／−）は付けない（106）。段と元の順は遅延の右の隠した列に持つ（段の絞り込みと集計に使う。並べ替えの後は「元の順」で戻す。使うときは列を再表示する）
- Excel の文の列は折り返さず 1 行。L1〜L5 は、その段の行と下の全部の行に値を入れる（空欄にしない。絞り込み・並べ替えで値が残る。2026-12-20 オーナー指摘 108）。同じ値が続くかたまりの最初の行だけ黒字で、狭い幅の列から右の空いた列へはみ出して見せ（線表を広く見せる）、2 行目からは字を行の背景の色にして見せない。見せ方は条件付き書式（上の行と同じ値で上の行が見えていれば背景の色・それ以外は黒）で持ち、並べ替えや絞り込みの後も、かたまりの最初の見える行が黒になる。L6 の作業の名前が既定の 5 つより長ければ「（2 回目）」を「 2」に縮め、元の名前はセルのコメントに入れる
- L1〜L5 の名前が右の空いた列に入りきらないシートは、L6 作業の列を入る幅まで広げる（略さない。spec_check の W4）
- 行の背景の色は見える左の列の全部に付ける（上の表）
- 線表の 1 行は上の段が予定、下の段が実績。色は状況で変える（未着手・作業中・レビュー中・完了・保留。予定は淡い色、実績は濃い色）。予定の終了を過ぎた実績は赤、終わっていないのに予定の終了を過ぎた日は薄い赤。色の凡例は見出しの上の 4 行（状況の色・線表・行の色・その他）に、本体と同じ色で塗った札で置く
- 遅延（日）が 1 以上は赤字（L1〜L5 のまとめの行と、集計の遅れの表も）
- 日付は短い形で見せる（セルの値は日付のまま）: シートの作業の日付が 1 つの年に収まれば `m/d` で見出しに年（「予定の開始（2027）」の形）、年をまたげば `yy/m/d`
- チーム・担当者は短い呼び名（SH の ID なら `abbr` → `label` → `role`）で出し、元の呼び名と違えばセルのコメントに元の呼び名を入れる
- 状況（`status`。一覧 `wbs_status`: 未着手・作業中・レビュー中・完了・保留）: 書かなければ実績から決める（実績の終了 → 完了・実績の開始 → 作業中・どちらも無い → 未着手）。Excel では状況は手で選ぶ（実績の終了を入れても自動では完了にしない。食い違いは色で知らせる）
- 実績: `actual_start`・`actual_end`（日付）。作業の辞書か、`steps: []` の行に書く
- Excel の L1〜L5 の行（予定・実績の開始・終了、状況、遅延）は L6 の行のまとめの数式。原本には書かない。遅延はまとめの予定の終了と実績の終了（終わっていなければ L6 の最後の実績と今日の遅い方）の差で、L6 の遅延の最大ではない
- フェーズのシートの線表は、そのフェーズの作業の日付（予定・実績）と大日程の期間だけを出す（最後の日付の 2 週間後まで）

spec_check（W）:
- W1（エラー）: `phase`・`task` が無い・`phase` が `schedule` の一番上の段に無い・予定か実績の開始が終了より後・`steps` が並びでない
- W2（警告）: 領域・作業範囲・成果物・担当・予定の日付が無い・状況が一覧に無い・完了なのに実績の終了が無い・実績の終了があるのに完了でない・
  フェーズの期間の外にはみ出す・同じフェーズの作業が `schedule` の下の段と `wbs` の両方にある・フェーズ（`schedule` の一番上の段）の名前が汎用版で言い換えた古い名前（「稼働後の支え」→「運用保守」。2026-12-20 オーナー指摘 107）。古い名前のままでも作れる
- W3（警告）: Excel のチーム・担当者の列に出す呼び名が全角 8 字分を超える（列が広がり線表が右へ押される）。SH の ID なら `stakeholders.yaml` の行に `abbr`（8 字までの略した呼び名。WBS の Excel の狭い列だけに使い、図の `label` は変えない）を書く
- W4（警告）: L1〜L5 の名前が右の空いた列（L1 の行は自分の列から担当者の列まで、L2〜L5 の行は遅延の列まで）に入りきらず、Excel が L6 作業の列を広げた（略さないための安全網。線表が右へ押される）。原本に短い名前を書く（総合テストの行は観点と要件の `label`。`wbs_plan` で行を作り直す）
- W5（作業の前後関係。下の節）: 先に終わるはずの行の予定の終了が後の行の予定の開始より後・前後関係の輪・`after` の ID が無い・同じ `key` の行が 2 つ・L6 の作業の並びや日付が逆（エラー）/ 後の行が同じ領域の先の行より上にある（警告）
- W7（警告）: 成果物の行の文書 ID が目録に無い・章の範囲が目録の `parts` の番号に無いか読めない・人が書いた行の「名前（…の章）」が章に当たらない
- W8（警告）: 作らない文書（目録で `status: 廃止`・テーラリングで作成しない）の行、テーラリングで作らない作業（データの照合・移行リハーサル）の行がある。作業の行は `key` で当てる（`templates/standards/tailoring-defaults.yaml` の `activity_rows` の `covers`。案件で足すなら `tailoring.yaml` の作業の行に `rows: [mig:x]`。`auto: true` の行は写し直しで消えるので `auto` を消して書く）
- W9（警告）: 作成の作業（最初の作業）が終わった成果物の行に、生成したファイルが `deliverables/` に無い。一度も生成していない案件では出さない
- W10（警告。高）: 1 つの文書を章の範囲で分けた行が 3 行より多い（手で足した行も数える）。要件定義の文書（番号が R の文書）は同じフェーズの行を全部数え、業務・機能の名前で分けた行（「（受注の章）」など。1 行でも）・1 行の中で章が続いていない行（「1・4」）・行どうしで重なる章・どの行にも無い章があっても止める。業務の話は文書の色々な頁にまたがり、行ごとの担当の範囲が頁で切れないため（オーナー 2026-12-24）。分けるのは目次の章の連続した範囲だけ（章を指せば下の節も含む）。業務ごとの客先レビューは、作業の段（「客先レビュー（受注）」）で持つ
- W11（警告）: 業務・サブシステムで分かれる文書（目録の `each.of: businesses`・`split`）の行とファイルが 1 対 1 でない（単位に無い行・行の無いファイル・同じ単位の 2 行）。業務で分かれる文書は、業務の行が 1 つでもあるときだけ見る
- W6（警告）: 同じフェーズ・同じ作業範囲（業務。同じ名前か片方が頭に当たる。「共通」は比べない）に、人が書いた行（`from` が無い）と `wbs_plan` が設計の原本から作った行（`key` が `impl:` など）の両方がある。同じ作業を二重に数えている疑い。人の行を消すか、`after` で役割を分ける
- 見本: `templates/sheets/sample-wbs.yaml`（`uv run python tools/wbs_sheet.py --sample out.xlsx` で Excel を作れる）

#### 作業の前後関係（`after`。2026-12-20 オーナー指摘 110）

「作業 A が終わらないと作業 B に入れないのに、順番が B からになっていないか（受注登録は商品マスタが無いとできない）」「全てのフェーズ・フェーズをまたいでも同じ（システム要件定義が完了していないのに外部 IF 一覧は作れない）」を確かめて直す。目的は出来上がった WBS（原本と Excel）に前後関係の矛盾が無いこと。`tools/wbs_deps.py`。

- 先行の集め方:
  1. **人が書く**: 行の `after: [ID…]`。`wbs.items` の行の ID は `key`（人の行は任意の名前を書く）、`schedule` の行の ID は WBS 番号。`wbs.items` の行から `schedule` の番号を指してもよい。`schedule` の行は前の書き方の `depends_on` も読む。導いた先行が実務に合わない（並行で始めてよい）ときは行に `not_after: [ID…]` を書いて外す
  2. **文書のつながり**（全部のフェーズ）: 文書の目録（`documents.yaml`）の `feeds`（ある文書を元にする次の文書。成果物の関連の図の線）で、元の文書の行が最後の作業（客先の承認と指摘の修正）まで終わってから、次の文書の行に入る（オーナー確認 2026-12-20）
     - 行 → 文書: 行の成果物（`deliverable`）が文書の ID か、文書の名前か、「文書の名前（…）」（章や対象を括弧で足した形。「システム要件定義書（外部 IF の章）」「画面詳細設計書（ログイン）」）
     - 元の文書の行が前のフェーズのとき（同じフェーズなら `wbs_plan` の工程の順で前。フェーズの原本の順: 基本設計 → 詳細設計 → 実装 → 内部結合テスト → 外部結合テスト → 総合テスト → 受入テスト）だけ導く。同じフェーズの同じ工程の文書どうしは章ごとに並行で進めるのが普通なので導かない（要るなら `after`）
     - 両方の行に作業範囲（`scope`）があって違う業務なら導かない（受注の要件 → 出荷の設計 は先行にしない。「共通」はどれにも当たる）
  3. **フェーズゲート**: 大日程のフェーズ（一番上の段）の `after` に承認の行（`gate` を持つ行）があれば、そのフェーズの全部の行はゲートの行の後
  4. **データ**（実装のフェーズの行だけ）: 機能 F が使う（読む・変える・消す）データ E を作る機能が G だけなら、F の実装の行は G の実装の行の後。作り手と使い手は設計の CRUD（`crud.yaml`。C が作る、R・U・D が使う）と、機能要件のデータの行（`kind: データ` の `inputs` = 作る機能の名前、`outputs` = 使う機能の名前）から引く。両方の名前は「（…）」と末尾の「のマスタ」「マスタ」「のデータ」「データ」を除いて突き合わせる。作り手は設計の CRUD にあればそれだけ、無ければ機能要件から。**作り手が 2 つ以上なら導かない**（どれの後かを決められない。要るなら `after` で書く）
     - 機能 → 行: `wbs_plan` が作った行（`key` が `impl:FN-…`）。それが無い機能だけ、実装のフェーズの人の行のうち作業範囲（`scope`）が機能の業務と同じもの（同じ名前が無ければ片方がもう片方の頭に当たるもの。「マスタ」と「マスタの管理」）
     - F と G の両方を受け持つ行と、`wbs_plan` が作った同じ L4（同じ画面などの単位。一緒に作る）の行どうしは、前後を導かない
  5. **テストの段**（実装と単体テスト → 内部結合 → 外部結合 → 総合 → 受入。フェーズの原本の順）: `wbs_plan` が作った実装の次の段の行は、同じ作業範囲（業務）の実装の行（`impl:`。単体テストの実施まで含む）の後。その先の段の行は、同じ業務の前の段の行の後（同じ業務の行が無ければ前の段の全部の行の後）。行の無い段は飛ばす
  6. **行の中の作業（L6）の順**: 作成 → 内部レビュー → 内部指摘の修正 → 客先レビュー → 客先指摘の修正（`wbs.steps` と、`wbs_plan` の工程ごとの並び。「（2 回目）」は 2 周目）
- 確かめ（spec_check の W5）: 先行の予定の終了 > 後続の予定の開始 はエラー（同じ日に終わって始まるのはよい）。L6 の並びが逆・作業ごとに日付を書いた行で前の作業の予定の終了 > 次の作業の予定の開始 もエラー。後続が Excel の並びで先行より上は警告（`wbs.items` は Excel と同じ組み分けで同じ領域の中だけ。領域は並行に進む組なので比べない。`schedule` は書いた順）。輪・無い ID・同じ `key` はエラー。どれも、どの行とどの行か（Excel の WBS 番号と名前）と、なぜ先行か（人が書いた先行・文書のつながり・ゲート・データ）を出す
- 直し: `uv run python tools/wbs_plan.py deps` で破れと直す案を見せ、`--write` で `plan.yaml` に書く（人が書いた日付は知らせるだけ。`--move-human` を足すと動かす）。`from-design`・`from-requirements` の `--write` の後にも自動で回し、作った行を最初から矛盾なく置く
  - 直すのは `wbs.items` だけ。`schedule` の破れは見せるだけ（人が直す）
  - 並び: 同じ親（フェーズ → 領域 → 作業範囲 → タスク）の中で、先行を含む組を、それを要る組の最初の行の直前へ動かす（動くのは前へ出す組の行だけ。浅いコメントと空行は動かさない）
  - 日付（前へは動かさない。土日と `wbs.holidays` を除いた営業日で数える）:
    - `wbs_plan` が仮に置いた行（`from: 設計`・`要件の想定`。実績なし。多くはフェーズ全体の期間）は、破れのあるつながりの中では期間を保たず、フェーズの窓の中で前後関係の順に割り付け直す。開始は先行の予定の終了の次の営業日（先行が無ければ今の開始）、長さは「置く日からフェーズの終わりまでの営業日 × 行の重み ÷ そこから後ろへ続く鎖の重みの合計」（今の終わりより後へは伸ばさない。1 日より短くしない）。重みは見積の作業日数の標準（`estimate.yaml` の `work_days.types`。工程〔設計・実装・テスト・移行〕と規模の単位〔画面・機能・帳票・外部 IF〕の 1 単位あたりの日数の合計）。見積が無いか当たらなければ 1（等分）
    - 人が書いた行は、先行の予定の終了の次の営業日へ後ろにずらす案を「知らせる」だけで書かない。`--move-human` のときだけ書く（期間〔営業日の数〕は保つ）
    - **それでもフェーズの終わりを越える行があれば、その行と後ろへ続く行は書かず、「計画がフェーズに入りきらない」とエラーで知らせる**（終了コード 1。フェーズの期間・作業の量・前後関係を人が見直す）。前の行と関わらない行は書く
    - 作業ごとに日付を書いた行は、行ごとは動かさず、日付を書いた作業を前の作業の後ろへずらす（期間は保つ）
    - 実績のある行・作業は動かさず、知らせる
- Excel には何も足さない（直した後の WBS に矛盾が無いことが目的。2026-12-20 オーナー指摘）

#### 設計以降の段の意味と、設計の原本から作る行（2026-12-20 オーナー指摘）

「設計以降は基本設計の成果物が変わったので記載粒度が変わる。実装の WBS は L4 が画面（もしくはモジュール）、L5 が機能名」と
「基本設計は 1 業務レベルでまとめて。詳細設計書は記載の粒度でいい」を受けて、基本設計は業務ごと、
詳細設計以降の工程は同じ単位（画面・帳票・バッチ・外部 IF・モジュール）でつながるようにする。L1 は今までどおりフェーズ（`schedule` の一番上の段）。

| 工程 | L3 作業範囲 | L4 タスク | L5 成果物 | L6 作業の既定 |
|---|---|---|---|---|
| 基本設計 | 業務（業務ごとの基本設計書と同じ分け方。要件の業務、マスタは画面ごとの○○マスタ、ログイン・メニューと横断のものは共通） | 「{業務}の基本設計」。共通は「方式」「一覧」「結合テスト仕様書」 | 業務ごとの基本設計書（1 業務 1 行）。方式は方式設計書、一覧は一覧の文書、結合テスト仕様書はシナリオごと | 作成・内部レビュー・内部指摘の修正・客先レビュー・客先指摘の修正 |
| 詳細設計 | 同上 | 実装と同じ単位（画面。画面の無い処理は帳票 → バッチ → 外部 IF → モジュールの順に先に当たる単位）。共通は「データ」「モジュール設計書」 | その単位の詳細設計書（画面詳細設計書・機能詳細設計書（機能ごと）・帳票詳細設計書・バッチ詳細設計書・IF 詳細設計書）と単体テスト仕様書（機能ごと）。データは主題領域ごとに L4（「データ（受注）」）で、物理 ER 図（主題領域ごと）とテーブル定義書（テーブルごと）、終わりに DDL の 1 行。モジュール設計書はモジュールごと | 作成・内部レビュー・内部指摘の修正 |
| 実装 | 同上 | 画面（画面の無い処理は帳票・バッチ・外部 IF・モジュール） | 機能名。画面は「画面の表示と入力」、帳票は「帳票の出力」の行も持つ | 実装・単体テスト作成・単体テスト実施・コードレビュー・指摘の修正 |
| 内部結合テスト | 業務（シナリオの機能の業務） | 内部結合テストのシナリオ（`integration-tests.yaml`。業務の流れ） | パターン | テストの準備・テスト実施・不具合の修正・再テスト・結果のレビュー |
| 外部結合テスト | 同上 | 外部結合テストのシナリオ（`external-tests.yaml`。外部 IF ごと） | パターン | 相手のシステムとの日程の調整・テストの準備・テスト実施・不具合の修正・再テスト・結果のレビュー |
| 総合テスト | 業務（業務要件の業務）・非機能 | 要件（短い名前 `label` が先） | 観点（全体テスト計画の `system_test.viewpoints`。短い名前 `label` が先で、問いの文は行の `note`） | テストの準備・テスト実施・不具合の修正・再テスト・内部レビュー・客先レビュー |
| 受入テスト | 業務（受入テストのシナリオの業務。無ければ共通） | 「受入テストの実施」（発注元。担当は全体テスト計画の受入テストの段の `owner`）と「受入テストの支援」（開発側のテストのチーム。業務ごとに 1 行） | 実施は受入テストのシナリオ（`docs/02-design/06-tests/acceptance-tests.yaml` の `items`。無ければ「受入テストの結果」の 1 行）、支援は「問合せと不具合の記録」 | 実施: テスト実施・結果の判定・受入の判断。支援: 環境とデータの準備・操作の説明・問合せへの回答・不具合の修正・再テストの支援 |

- 機能はどれか 1 つの単位にだけ入る（詳細設計の機能詳細設計書と単体テスト仕様書・実装の機能が同じ L4 の下に並ぶ）。基本設計の行は業務ごとに 1 行
- 行は `tools/wbs_plan.py` が作る（WBS の Excel の `tools/wbs_sheet.py` は変えない。既定と違う L6 の並びは行の `steps` に書き、比は `wbs.split` に無い名前だけ足す）
  - `from-catalog`（プロジェクト計画の段）: テーラリングで作る文書（目録）から L5 の粗い行（`from: 目録`。`tools/wbs_catalog.py`）。1 成果物 1 行。要件定義の文書だけ、目次の自然な区切り（目録の `wbs_rows`）で章の範囲に分ける（上限 3 行。案件は `wbs.doc_rows: {DOC-R01: ["1-3", "4-7"]}` で変える。`[]` で 1 行。4 行以上は道具が止める）。サブシステムで分かれる文書はファイルの単位（`SS-NN`）ごとに 1 行。移行のフェーズは全種別で置く（移行計画書と移行手順書。`data_migration: 有` はデータ移行設計・項目移行対応表・移行ツール・照合・移行リハーサルも）。`key` は `req:DOC-R01#1-2`・`mig:DOC-D04`・`mig:reconcile` の形。目録にまだ無い移行手順書は `mig:P06`（目録に入ったら道具が `mig:DOC-P06` に直す）。同じ文書の手の行・設計の行があれば足さない。`--write`（`--apply`）で書く
  - `from-requirements`: 要件の承認の後。想定の画面（`functional-requirements.yaml` の `screens`）と機能要件（種類が機能・帳票・外部IF・データ）から**仮の行**（L4 の終わりに「（仮）」）。規模は見積の `sizes` と同じ数え方
  - `from-design`: 設計の原本（`docs/02-design/`・`specs/design/`）から。設計チームの終わり方で行う
  - どれも差を見せるだけで、`--write` で書く。**既存の行は消さない**。無い `key` の行を足し、仮の行（`from: 要件の想定`・実績なし・1 行の書き方）は設計の行で置き換える。`from-catalog` の文書の行は、同じ文書の 1 件ごとの行ができて実績が無ければ置き換える（画面詳細設計書の行 → 画面ごとの行）。人の行と違う・原本に無くなった・同じフェーズに人の行がある は表示だけ
  - 日付はフェーズの期間を仮に入れる（1 つのフェーズに工程が 2 つあれば前から等分）。担当と日付は PM が割り振る

#### Excel で直した WBS の取り込み（`tools/wbs_sync.py`）

人は `deliverables/` の WBS の Excel を直し、`deliverables/_incoming/wbs/` に置く（決めた 1 人が git に上げる）。`uv run python tools/wbs_sync.py` で案、`--apply` で `plan.yaml` の `wbs` に書く。

- 取り込むもの: 状況・予定と実績の日付・チーム・担当者・作業（L6）の名前、行の追加と削除。L1〜L5 の名前は取り込まない
- 行と作業の削除は、フィルタ中の削除や並べ替えの失敗でも起きるので、`--apply` だけでは消さずに差として見せる。`--apply --apply-deletes` で消す。実績（開始・終了の実績か、未着手でない状況）のある行があれば、何も書かずに止めて理由を出す
- 突き合わせた行の L1〜L5 の名前が作ったときと違う・作業の名前が同じ成果物の中で入れ替わっている・「取込の基準」に無い元の順の行があるときは、何も書かずに止める（見える列だけの並べ替えや、基準の欠けで別の行に取り込まないように）
- 突き合わせは隠したシート「取込の基準」（作ったときの値。画面の「再表示」に出ない）と隠した列「元の順」。行を写して足すと元の順が同じになるので、作ったときの値に近い方を元の行にする
- 人だけが直した欄は取り込み、原本だけが変わった欄は残す。両方が同じ欄を違う値にした欄は衝突で、`--choose 1=excel,2=plan` か `--prefer excel|plan` で選ぶまで書かない
- 足した成果物の行は手の行（`key` なし）になる。`from-*` は手の行を書き換えない
- 「取込の基準」は確かめの値を持つ。作った後に基準が書き換わっていれば、直しが黙って落ちるので何も書かずに止める（直しは作り直した Excel に手で入れ直す）。確かめの値が無いときも止める。前の版で作った Excel だと人が分かっているときだけ、`--accept-unverified-base` を付けて取り込む（知らせが案に残る）
- 前の版で作った Excel（「取込の基準」が無い）は取り込めない。作り直した Excel に直しを移す

```yaml
# plan.yaml
wbs:
  phase_kinds: {"3": [基本設計, 詳細設計], "4": 実装, "5": [内部結合テスト, 外部結合テスト]}   # 任意。フェーズが設計以降のどの工程か。無ければ名前からフェーズの原本で推す（「設計」は基本と詳細、「テスト」は内部結合・外部結合・総合・受入、単体テストは実装。束ねた名前は W12 で知らせる）
  kind_steps:                        # 任意。工程ごとの L6 の既定（上の表の既定を変えるとき）
    実装: {steps: [実装, 単体テスト作成, 単体テスト実施, コードレビュー, 指摘の修正], split: {実装: 4, 単体テスト作成: 2}}
  items:
    - {key: "impl:FN-001", from: 設計, phase: "4", area: アプリ, scope: 受注, task: 受注登録（画面）, deliverable: 受注登録,
       by: SH-18, start: 2027-07-05, end: 2027-10-29,
       steps: [実装, 単体テスト作成, 単体テスト実施, コードレビュー, 指摘の修正]}
```

- `key`: 突き合わせの鍵（工程の略 + 原本の ID。略はフェーズの原本の `prefix`: `bd` 基本設計・`dd` 詳細設計・`impl` 実装・`it` 内部結合テスト・`xt` 外部結合テスト・`st` 総合テスト・`at` 受入テスト・`mig` 移行。前の版の結合テストの行 `it:` は内部結合テストとして読み、`wbs_plan.py phases --write` が外部 IF を通るシナリオの行を `xt:` に直す。受入テストは `at:DO:AT-01`（実施）・`at:SUP:受注`（支援）。基本設計の業務は業務の ID（`bd:BP-01`。マスタは画面の ID、共通は `bd:共通`）、機能詳細設計書は `dd:FD:FN-001`、単体テスト仕様書は `dd:FN-001`）。道具が付ける。人が書く行には要らない。総合テストは観点が指す要件の ID を「+」でつなぐ（例 `st:NF-10+NF-11`。同じ要件の 2 つ目の観点からは `#2` …）
- `from`: `設計` か `要件の想定`（道具が作った行の元）。人が直した行も `from` を残してよい（実績が入れば置き換えない）
- 担当: `by` はチーム（PJ の体制 `team` の行の `who`。工程の言葉（設計・実装・テスト）と「チーム」を含む役割の行から引く）、`person` は担当者（個人名。その体制の行に `person` があれば）。引けなければ空

### PJ の目標と運営（`project_goals`・`management`。2026-12-20 追記）

`plan.yaml` の 2 つの節。PJ 計画書（DOC-P01）の HTML と PowerPoint に出す（`tools/pj_manage.py`）。人が読む面に項目名は出さない。各節は「何を決めるか・どう読むか」の文＋方針の文＋表で組む。

- **`project_goals`**: 開発側（受託側）の PJ の目標と達成基準。PJ 計画書の最初の頁（第 1 部の先頭・スライドの最初の章の 1 枚目）。発注元の業務の目的（`purpose`。RFP の写し）とは分けて持つ（業務の目的は発注元が稼働の後に測る。ここは開発側が契約の期間のうちに果たすこと）
- **`management`**: PJ の運営。PJ 計画書の第 4 部「PJ の運営」とスライドの章「PJ の運営」。品質管理 → 障害管理 → エスカレーション → 運用保守 → 変更管理 → コミュニケーション → 構成管理 → 文書管理 → レビュー管理 の順で出す（レビュー管理は `documents` の `place`・`folders`・`flow`・`versioning` から作る）。課題管理（`issues`）とリスク管理（`risks`）は第 2 部「課題とリスク」とスライドの課題とリスクの枚に出す（オーナー指摘 98。2026-12-20）。個々の課題・リスクの一覧は PJ 計画書に載せず、課題管理簿・リスク管理簿（Excel。DOC-P12-DS・DOC-P13-DS。原本は `risks.yaml`）で管理する
- 記載事項の一覧: `templates/checklists/pj-management.yaml`（PJ 運営の記載事項。M.1〜M.13。M.10・M.11 は課題管理・リスク管理、M.13 はレビュー管理）。スライドの網羅の検査（`PM:`）と spec_check の O2 が使う

```yaml
# plan.yaml
project_goals:
  policy: 発注元が業務の目的を果たせるように、契約で約束した納期・範囲・品質・費用を守ることを目標にする   # なぜこの目標か（文）
  items:                             # 観点ごとに 1 行。納期・範囲・品質・費用は必須の観点（案件で「体制」「安全」などを足してよい）
    - aspect: 納期                   # 観点
      goal: 2028-01-11 に全機能・全拠点で稼働する       # 目標
      criteria: 稼働の日が動かない。フェーズゲートを予定の日に通す  # 達成の基準（何を満たせば達成か）
      measure: マイルストーンの予定と実績の差           # 測り方
      when: 各フェーズゲートの日と稼働の日             # 測る時
      basis: [DC-001]                # 任意。根拠（決定・問合せ・RFP の ID）
management:
  quality:                           # 品質管理
    policy: ""
    goals: [{item: 文書の指摘の残り, target: 0 件, measure: レビュー指摘表, judge: 0 件で完了, when: 文書ごと}]
    reviews: [{target: 要件定義書, how: 内部レビュー → 客先レビュー, who: [SH-17], when: 文書ごと, record: レビュー指摘表}]
    standards: [{target: 文書, standard: 自前の様式, where: templates/}]
    review_criteria:               # 任意。レビューの指標の基準値（無い値は仮の値。書くと「決定」になる）
      internal_ratio_min: 0.5        # 内部で取れた割合の下限
      cause_share_max: 0.4           # 同じ原因の割合の上限（直した指摘が cause_min_count 件以上のとき）
      cause_min_count: 5
      answer_days: 5                 # 起票から回答までの目安の日数
  incident:                          # 障害管理
    policy: ""
    tool: 障害管理表（SharePoint）   # 起票の場所
    flow: [{step: 起票, who: 見つけた人, what: 障害管理表に起こす, within: 見つけてすぐ}]
    severity: [{level: 重大, definition: 業務が止まる, report: 30 分以内, to: [SH-06], target: 当日中に回避}]
  escalation:                        # エスカレーション（図。体制図の並び = 左に発注元・右に開発側、上ほど決める人 に上げる道を重ねる）
    policy: ""
    levels:                          # 下の段から順（図の矢印と表の「段」の番号 ①②…）。人は SH の ID で書くと側と段が関係者の一覧の役割から決まる（文字なら「開発側」を含むかで側）
      - {from: 開発側の担当, to: [SH-03], when: 作業が 1 日以上遅れる見込み, within: 気づいてから 2 時間}
      - {from: [SH-03], to: [SH-06], when: フェーズゲートの日に影響する, within: 1 営業日}
  operations:                        # 運用保守
    policy: ""
    team: [{role: 保守の担当, who: [SH-03], duty: 障害の対応, period: 稼働から 5 年}]
    contact: [{name: 問い合わせの窓口, who: [SH-06], hours: 平日 9〜18 時, means: メール}]
    in_scope: [障害の対応]           # 保守の範囲
    out_of_scope: [機能の追加]       # 対象外
    handover: [{what: 運用の手順書, from: 設計のチーム, to: 保守の担当, when: 稼働の 1 か月前}]
  issue_change:                      # 変更管理（第 4 部。図: 起票 → 影響の調査 → 判断 → 反映 → 完了。書かない項目は既定。上の change_control の文もこの節に出す）
    policy: ""
    flow: [{step: 起票, who: 依頼を受けた人, what: 変更管理台帳に起こす, place: 台帳, within: 受けた日のうち}]
    ledger: {name: 変更管理台帳（Excel）, where: SharePoint, owner: 開発側の PM, columns: [番号, 内容, 影響, 判断], approve: ステアリング会議}   # 文字だけでもよい
    deciders: [{size: 工数・日程・費用が変わる, who: 発注元の PM と開発側の PM, meeting: ステアリング会議}]   # 判断者と会議体
    contract: [{case: 範囲の追加・変更で工数が増える, handling: 追加費用。見積もりを出して合意してから手を付ける}]   # 契約の扱い
  communication:                     # コミュニケーション（会議体の外の連絡と報告。決める場は meetings）
    policy: ""
    channels: [{what: 週次の進み具合, means: メール, to: [SH-06], when: 毎週金曜}]
  configuration:                     # 構成管理
    policy: ""
    versioning: 要件の承認と設計の承認で版を付ける   # 版の付け方（文。客先が読むので PR・main・CI・req/vN などの内部の語を書かない）
    items: [{target: 原本, where: 案件のリポジトリ, how: 変更は確認と承認を経て反映する, who: [SH-03]}]
  documents:                         # 文書管理（図: 版数の上げ方）とレビュー管理（図: レビューの流れ）。文書管理の表は任意（既定が出る。書いた表が勝つ）
    # structure_policy: ""             # 文書管理: 置き方の考え方（文）
    # history: ""                      # 文書管理: 改版履歴の書き方（文）
    # layout: [{folder: deliverables/20-要件定義/, docs: 要件定義書}]   # 既定は目録と tools/deliverable_paths.py から作る
    # numbering: [{version: v1, when: 発注元が承認した, approve: 発注元, reason: 以後の変更の基準にする, optional: false}]
    # naming: [{part: 全体の形, rule: "{成果物 ID}_{名前}.{拡張子}", example: DOC-P01_PJ計画書.pptx}]
    # retention: [{target: 承認した版, where: リポジトリと共有の場, period: 保守の契約の終了まで, dispose: 同意を得て削除}]
    # access: [{who: 発注元の担当, range: 客先向けの成果物, can: 閲覧と指摘}]
    # boundary: [{target: プログラム, section: 構成管理, version: 構成管理の版}]
    policy: ""                       # 以下はレビュー管理
    place: {name: SharePoint, where: PJ のサイトの「レビュー」ライブラリ, how: 文書ごとのフォルダに置く, notify: Teams で知らせる}   # 文字だけでもよい
    folders:                         # 任意。既定は下の 3 つ（キーは固定、名前を変えられる。並びで書いてもよい）
      requesting: 01.レビュー依頼中
      addressed: 02.レビュー指摘対応済
      done: 03.レビュー完了
    roles: {author: 作成者, reviewer: レビューア}   # 任意。流れの「誰が」の既定
    versioning: ""                   # 任意。完了の後の改版の文（既定: 版数を上げて改版履歴に書き、依頼中に置いて再びレビュー）
    flow: [{who: 作成者, what: 文書を置き依頼する, folder: requesting}]   # 任意。書かなければ既定の 5 段（依頼 → 指摘 → 直して移す → 確かめて完了 → 改版）
  issues:                            # 任意。課題管理（第 2 部。図: 起票から完了までの流れ）。書かない項目は既定（tools/pj_manage.py の mgmt_default）
    policy: ""                       # 既定: 課題管理簿（Excel）で 1 件ずつ管理する、の文
    ledger: {name: 課題管理簿（Excel）, doc: DOC-P12-DS, where: "", owner: 開発側の PM, customer: "", states: "", columns: []}   # 書いた項目だけ既定を上書き
    flow: [{step: 起票, who: 見つけた人, what: 課題管理簿に起こす, place: 台帳, within: 見つけた日のうち}]   # place は連携の場（会議体・エスカレーション）
    done: [{state: 完了, condition: 対応策を実施し、起票した人が確かめた, who: 起票した人}]   # 何をもって完了とするか
    review: ""                       # 見直しの頻度（文）
  risks:                             # 任意。リスク管理（第 2 部。図: 識別 → 評価 → 対応の方針 → 監視）。形は issues と同じ＋次の 2 つ
    assess: ""                       # 評価の仕方（影響度 × 発生確率）
    responses: [{name: 回避, meaning: 要因を取り除く}]   # 対応の方針（既定: 回避・低減・移転・受容）
  findings:                          # 任意。客先レビューの指摘（第 4 部。図: 起票 → 回答・修正 → 客先の確認 → 完了）。形は issues と同じ＋wbs
    wbs: ""                          # WBS とのつながり（既定: レビューの 4 作業の工数と、客先の 2 作業の日付）
```

- 課題管理・リスク管理の既定の会議体の名前は `meetings` の名前（「定例」「ステアリング」を含むもの）、台帳の置き場所は`documents.place` から取る。台帳の状態は `docs/lists.yaml` の対応状況（未着手・対応中・完了・取り下げ）
- 客先レビューの指摘の節（`findings`）の台帳は成果物ごとのレビュー指摘表（DOC-P15。`tools/review_sheet.py`）。台帳は共有の場（SharePoint 等。`documents.place` の名前を出す）で発注元と回し、リポジトリには雛形を置く。状態は台帳の状態（未着手・対応中・回答済・確認待ち・再指摘・完了・対応しない）で、成果物の客先レビューの完了は下の 4 つの条件（オーナー指摘 111、管理の台帳の設計 2026-12-24）。節には区分と重要度の定義の表も出る。品質管理の節（`management.quality`）を書いた案件には、レビューの指標と基準値の表が出る
- PJ 計画書（客先向け）の課題・リスクの章には、社内の管理の道具（GitHub の Issues・Projects など）を書かない。発注元とのやり取り（起票の受け付け・状況の共有・完了の確認）は Excel の台帳で行う

- 人の列（`who`・`from`・`to`）は SH の ID でも文字でもよい（ID は呼び名で出す）
- レビュー管理の節には、WBS の L6 のうちレビューの作業（`wbs.steps` の「〜レビュー」）がこの流れに当たる旨を出す
- 品質管理の節（何か書いてあるとき）には「客先の指摘の扱いは節「客先レビューの指摘」による」とだけ注記する。台帳・流れ・完了の条件は節「客先レビューの指摘」が書く（下の「客先のレビュー指摘表」）
- コミュニケーションの節には、決める場は会議体（`meetings`）だと出す。変更管理の節には `change_control` の文を出す
- spec_check（O）:
  - O1（エラー）: `project_goals` が無い・行に目標・達成の基準・測り方が無い。（警告。`--release req` ではエラー）: 測る時が無い・必須の観点（納期・範囲・品質・費用）の欠け・TBD。なぜこの目標かの文が無い（警告）
  - O2（警告。`--release req` ではエラー）: `management` が無い・PJ 運営の記載事項の空き。（エラー）: 知らない節の名前・エスカレーションの段の誰から・誰へが無い・レビュー管理の流れの置く先が `requesting`・`addressed`・`done` でない
- 見本: 試しの案件に入れる案は持たない（汎用版の `templates/` には置かない）。`tests/tools/test_pj_manage.py` の `MANAGEMENT` が最小の例

#### review-analysis.yaml（レビューの指摘の社内の記録。`docs/00-project/`。2026-12-24 追記）

客先と回す台帳には出さない欄を持つ（社内の台帳の指摘の行は `rtype: 内部` を付けて分ける。回と No は台帳ごとに振るため）。行の枠は `review_sheet.py import --apply` が足し、欄は人かハーネスが埋める（完了の条件の横展開の直しと、再発防止に使う）。文書の章には入らない（`meta` は要らない）。

```yaml
items:
  - doc: DOC-R01
    round: 1
    "no": 3                      # no は引用符で囲む（囲まないと真偽値に化け、No として読めない）
    injected_phase: 当工程       # 当工程 / 前工程
    caught_by: 止められない      # 止められた（どの検査・観点で）/ 止められない
    prevention: ""               # backlog の番号・観点の ID
    spread_done: 済              # 横展開が「有」の指摘だけ。横展開先を直したら 済
wbs_hours:                       # 取込が WBS に入れた工数の控え（道具が書く。手で直さない）
  - {doc: DOC-R01, step: 客先レビュー, who: 情報システム部, ledger: 今の形, round: 1, hours: 2}   # ledger は 今の形 / 前の形（途中で移した成果物の、前の台帳の分）
```

### 開発計画（`development`）

`plan.yaml` の節。PJ 計画書（DOC-P01）の第 5 部「開発計画」とスライドの章「開発計画」に出す（`tools/pj_manage.py`）。**作る作業をどう進め、どう管理するか**を書く。PJ 全体の管理（品質・構成・変更など）は `management` にあり、同じことを 2 か所に書かない。

- 節: 開発の方針（`approach`）・工程と入口・出口（`stages`）・開発の進め方の決まり（`team`）・開発の標準（`standards`）・開発環境とツール（`environments`）・ソースの構成管理と変更の流れ（`source`）・進捗管理（`progress`）・開発の品質管理（`quality`）・リリースと移行への引き渡し（`release`）
- **`approach` は案件が書く**（方式・手法と、理由・適用範囲）。ほかの節は書かなくても、このハーネスが実際に行う進め方が出る。案件で変える項目だけを書く（書いた項目が勝つ。表は表ごとに丸ごと置き換わる）
- 第 5 部に出す役割の名前は、体制の表（`plan.yaml` の `team`）にある名前か、発注元・開発側にする（体制の表に無い役割を出さない）
- 章立てと粒度の参考: デジタル庁の「設計・開発実施計画書」「設計・開発実施要領」テンプレート例
- 記載事項の一覧は `templates/checklists/dev-plan.yaml`。スライドの網羅の検査（`DEV:`）と spec_check の O3 が使う

```yaml
# plan.yaml
development:
  approach:                          # 開発の方針（案件が書く）
    policy: ""                       # 全体の考え方（文）
    items: [{item: 開発手法, choice: ウォーターフォール, reason: 業務の範囲が決まっている, scope: 全体}]
  stages:                            # 工程と入口・出口（図: 工程の流れ）。任意。既定は 6 工程
    policy: ""
    items: [{stage: 要件定義, work: 要件を決める, entry: 要望がそろう, exit: 検査のエラーが 0 件, outputs: 要件定義書, approve: 発注元の確認}]
  team:                              # 開発の進め方の決まり。任意。担当の人数と呼び名はここに書かず、体制の表（plan.yaml の team）に書く
    policy: ""
    escalate: ""                     # 何回で上に上げるか（文）
    split: [{work: テストとコードを書く, maker: テストを先に作り実装する, checker: 差分を確認する, decide: 開発側}]   # decide は体制の表の役割か、発注元・開発側
  standards:                         # 開発の標準。任意
    policy: ""
    items: [{target: コード, standard: 層と依存の向きに従う, where: .claude/rules/coding.md, check: レビュー}]
  environments:                      # 開発環境とツール（図: 環境の分け方）。任意
    policy: ""
    items: [{env: 本番, use: 稼働, tools: AWS, data: 本番のデータ, deploy: 承認の後に自動で反映, optional: false}]   # optional: 必要なときだけ使う環境（図では破線）
    tools: [{use: 自動テスト, tool: pytest, version: 8.3}]
  source:                            # ソースの構成管理と変更の流れ（図: 変更の流れ）。任意
    policy: ""
    branch: ""                       # ブランチの決まり（文）
    flow: [{step: テストと実装, who: 作る者, what: テストを先に作り実装する, condition: テストの失敗を確認してから}]
    merge: [{condition: テストが全て成功, how: 自動の検査の結果}]
  progress:                          # 進捗管理。任意
    policy: ""
    delay: ""                        # 遅れと行き詰まりの扱い（文）
    items: [{what: 予定と実績, content: 作業ごとの遅れ, tool: WBS, who: 開発側の PM, when: 毎週}]
  quality:                           # 開発の品質管理。任意
    policy: ""
    goals: [{stage: 単体テスト, metric: テストの成功率, target: 100%, measure: 自動の検査, judge: 失敗が 0 件}]
  release:                           # リリースと移行への引き渡し。任意
    policy: ""
    handover: [{what: アプリ, when: 受入の後, condition: 受入のエビデンス, from: 開発側, to: 本番への反映の流れ}]
```

- spec_check（O3）: （警告。`--release req` ではエラー）`development` が無い・開発の方針の方式や理由の無い行。（エラー）知らない節の名前・節の形の違い

#### 客先のレビュー指摘表（DOC-P15。2026-12-20 オーナー指摘 111）

客先レビューの指摘は、成果物ごとのレビュー指摘表（Excel の台帳）で管理する。内部レビュー（受託側の中）の指摘は客先と回す台帳に置かず、同じ形の社内の台帳に分ける（2026-12-24 の決め）。**台帳は共有の場（SharePoint 等）で客先と回す**（オーナー 2026-12-20 夜）。リポジトリには空の雛形だけを置き、共有の場から落とした台帳をこのハーネスで「確認」「取込」する。原本の YAML は持たない（行は人が書く）。

- 対象: 要件定義・基本設計で作る成果物（目録の `stage` が要件定義か、`phase` が基本設計か、`stage` が設計で `phase` が詳細設計でないもの）。横断（問合せ一覧・用語集・決定の記録）・社内向け・廃止・様式違い（`-DS`・`-IPA`）・WBS は作らない。文書に `review: true / false` を書けば個別に決められる。個別の設計書（`each`）は文書の種類ごとに 1 つ
- 置き場所（`_` で始まるフォルダなので作り直しで消えず、`--check` で比べず、Pages に出ない。`deliverables/10-PJ管理/DOC-P15_レビュー指摘表/_集計/README.md` が説明する）:
  - `{成果物のフォルダ}/_レビュー/雛形/DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx`: 空の雛形。`render.py` が、ファイルを作れた成果物のうち雛形が無いものにだけ作る（上書きしない）。これを共有の場に置いて客先と回す
  - `{成果物のフォルダ}/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_{成果物 ID}_{成果物のファイル名}.xlsx`: **社内の台帳**の空の雛形（客先に渡さない）。レビューの種類は内部だけを選べ、ヘッダのレビュー者は開発側の人から出る
  - `{成果物のフォルダ}/_レビュー/`: 取り込んだ、成果物ごとに最新の台帳（`import --apply` が同じ成果物の前の台帳と入れ替える。人は直さない）
  - `10-PJ管理/DOC-P15_レビュー指摘表/_集計/DOC-P15_レビュー指摘の集計.xlsx`: 全シート集計（値。人は書かない生成物。客先と行うレビューだけを数え、客先と共有してよい）。`tools/review_summary.py` が 各成果物の `_レビュー/` の台帳の全部から作る。`import --apply` のたびと、`render.py`（取り込んだ台帳があり、集計が台帳と合っていないとき）が作り直す
- 共有の場の置き場所は新しい項目を持たず、`plan.yaml` の `management.documents.place`（レビューの依頼の場所）を使う。PJ 計画書の節「客先レビューの指摘」が台帳の置き場所として引く
- 形（管理の台帳の設計 2026-12-24 オーナー承認）。台帳で決めることは、完了してよいか・品質は足りるか・工数の実績・誰の責任と費用か・再発防止の 5 つ。欄はその判断に要るものに絞り、人が書く欄は一覧から選ぶ（定義は「記入のしかた」のシート）

| シート | 欄（1 行の単位） | 書く側 |
|---|---|---|
| 指摘（上の欄。レビューの記録を兼ねる） | 起票日・レビュー日・完了日・結論（合格 / 条件つき合格 / 再レビュー）・レビュー者 5 人と、名前の左横にその人の工数（時間） | 発注元 |
| 指摘（上の欄） | 対象の成果物・対象の版・指摘対応者 5 人と、名前の左横にその人の工数（時間）。工数の計は数式 | 開発側 |
| 指摘（1 行 1 指摘） | No・回・指摘箇所・区分・重要度・指摘内容・レビュー者・起票日・確認日 | 発注元 |
| 指摘（1 行 1 指摘） | 対応方針・対応内容・原因・反映した版・横展開（有無と横展開先の成果物 ID）・指摘対応者・対応期限・回答日・状態 | 開発側 |

**工数は発注元と開発側の両方が、上の欄の自分の名前の左に書いて集計する**（2026-12-24 オーナー訂正。置き場所は 2026-12-26 から）。レビュー者の工数は、レビューと直しの確認の時間。名前の無い工数か、時間でない値がある台帳は取り込まない（RV3・RV10 のエラー）。6 人目からは行を挿入して足す（道具は「計」の行まで読む）。

**指摘が 0 件のレビュー**: 指摘の表は空のまま、上の欄（対象の版・レビュー日・完了日・結論・レビュー者と工数）だけを書く。完了の判定も WBS の案もこの欄から出る。

**2 回目以降のレビュー**: 新しいシートや台帳は作らず、同じ 1 枚に続ける。

- 指摘は同じ表の続きに書き、「回」を 2（3 回目は 3）にする。前の回の行は消さない
- 工数は、同じ人の欄にその回の時間を足す（`=2+0.5` と式で書けば内訳が残る）。新しい人は空いた行に書く。台帳の工数は全部の回の合計なので、取込は WBS にあるその人の時間との差だけを足す
- 対象の版・レビュー日・結論は、最後の回のものに書き換える。起票日は最初の回のまま。前の回の日付と直した版は、指摘の行の起票日と反映した版で分かる
- 条件つき合格の条件と再レビューの理由は、指摘の行（対応期限・対応内容）に書く

**内部と客先の振り分け**: 道具は台帳のファイル名（`指摘表_社内` があれば社内の台帳）で振り分ける。客先の台帳のレビュー者（上の欄と指摘の行）に開発側の人がいるか、社内の台帳のレビュー者に発注元の人がいれば取り込まない（RV16 のエラー。側は「関係者」のシートで見る）。2026-12-24 の形の台帳は、レビューの記録の「レビューの種類」が台帳の区分と違う・空き、指摘の回が空きか記録に無いときに止める。行を道具が別の台帳へ移すことはしない（渡した後の台帳を黙って書き換えないため）。客先と共有する集計・完了の判定・指摘の控えは客先の台帳だけから作り、内部で取れた割合などの両方の指摘を使う指標は社内の集計に出す。起票の案（`change_log.py draft`）は社内の台帳を読まない。

値の元: 結論の 3 段階はデジタル庁「工程レビュー実施手順書」の結果シート（了承・条件付き了承・要改善）に倣う。1 時間あたりの指摘の数（指摘件数 ÷ レビュー工数）は IPA「続 定量的品質予測のススメ」のレビュー指摘効率。成果物の規模と、規模で割った値は持たない（数え方が成果物の種類で違い、比べられない）。区分・重要度・原因の値は、発注元との責任と費用の分け方に要る区分として定めた（コードの欠陥分類の手法は文書レビューの区分には当てていない）。

- 色: 発注元が書く欄の見出しは濃い藍（`indigo`）に白の字、開発側が書く欄は薄い藍（`indigo_light`）に墨の字。帯の文字でも分かる（上の欄の左の項目名は色を分けず、書く側は「記入のしかた」の表で示す）
- 区分（6 つ）: 誤り・不足（直す）、改善の提案（直すかを協議）、質問（回答する。書き方が分かりにくいと分かったら区分は質問のまま対応方針「修正する」・原因「表現の不明確」）、要望（合意した範囲の外。変更管理台帳に起こし、対応内容に CR の番号）、確認の依頼（開発側が答えを持たない。問合せ一覧に起こし、対応内容に INQ の番号）
- 重要度: 高（業務・範囲・費用・日程に響く、他の文書に波及。直した後の再レビューで確認し、確認日を書く）・中（内容の誤り・不足で業務には響かない）・低（表記・体裁・誤字）
- 対応方針: 修正する / 回答のみ / 変更管理へ / 問合せへ / 次の工程で対応 / 対応しない
- 原因（「修正する」のとき必ず書く。起因は原因から決め、列を持たない）: 記載の誤り・考慮の漏れ・表現の不明確・文書間の不整合・標準・規約の違反・レビュー不足（前のレビューで見つけるべきだった誤り・抜け）（起因は開発側）、認識の相違（双方）、前提の変化・情報の提供待ち（発注元）
- 状態: 未着手 → 対応中 → 回答済 → 確認待ち → 完了。回答に納得できなければ再指摘（対応中に戻る）。直さないと合意したら対応しない
- 選ぶ値は道具が持つ（`tools/review_sheet.py`。集計と判定がこの値に依るため、`docs/lists.yaml` を変えても台帳には反映しない）
- 社内だけの欄（客先の台帳に出さない。`docs/00-project/review-analysis.yaml`）: 作り込み工程（当工程 / 前工程）・仕組みで止められたか・再発防止の行き先・横展開の直しの済。取込が直す指摘の行の枠を足し、欄は人かハーネスが埋める
- 成果物の客先レビューの完了の条件（全部）: (1) 残り（完了・対応しない以外）が 0 件 (2) 重要度「高」は再レビューで確認済み（確認日がある。2026-12-24 の形は後の回の記録がある） (3) 要望は変更管理台帳に・確認の依頼は問合せ一覧に起票済み (4) 横展開「有」は横展開先の直しが済 (5) 結論（最後の回）が合格か条件つき合格（条件つき合格は、対応期限を過ぎた指摘が残っていないこと）。満たしたら客先が上の欄の完了日を入れる
- 品質の指標（成果物ごと。内部で取れた割合と打つ手は社内の集計にだけ出す。基準値は `plan.yaml` の `management.quality.review_criteria`。決めていない値は「仮」）: レビューの工数・1 時間あたりの指摘の数（基準値は置かない）・重要度「高」の件数（1 件でもあれば再レビュー）・内部で取れた割合・原因の偏り（割合が超えたら再発防止）・回答の日数（超えた指摘を一覧）
- **前の形の台帳**（「レビューの記録」と「回の結論」のシートを持つ 2026-12-24 の形・2026-12-21 の 7 列の形・2026-12-20 の 19 列の形）も見出しの名前で読む（対応者 → 指摘対応者、対応ステータス → 状態、指摘者（客先）→ レビュー者 など）。2026-12-24 の形は回ごとの工数と結論もそのまま読む。無い欄は「分からない」と数え、確認で「前の形の台帳」と知らせる。生成器が作ったままの前の形の空の雛形は、今の形で作り直す（人が書いた雛形と、関係者に足した人は残す）
- **回している途中の台帳**: 前の形で始めた成果物は、終わるまで前の形の台帳で続けてよい。新しい雛形は、まだレビューを始めていない成果物から使う。途中で新しい雛形へ移すときは、次の回からの指摘と工数だけを書く（指摘の「回」は前の台帳の最後の回の次から。閉じていない指摘は、回・No・指摘内容を変えずに書き写して続ける）。取込は前の形の台帳を名前の終わりに `_前の形` を付けて `_レビュー/` に残し、2 つを合わせて数える。取り込み済みの指摘が消える台帳は RV17 で止める
- レビュー者・指摘対応者は台帳の「関係者」のシートの一覧（`stakeholders.yaml` の短い呼び名と、PJ の体制 `team` の `who` の個人。側も持つ）から選ぶ。人は一覧の下に足せる
- 集計: 台帳ごとの「集計」のシート（数式）に、状態・区分・重要度・原因・指摘対応者・回ごとの件数、工数（所属ごと・人ごと）、1 時間あたりの指摘の数、上の欄の日付と結論
- **全シート集計**（`tools/review_summary.py`）: 取り込んだ全部の台帳を 1 つの Excel に集める。台帳・社内の記録・基準値の指紋を Excel に持ち、`uv run python tools/review_summary.py --check` で古いかを見る

| シート | 中身 |
|---|---|
| 成果物ごと | 1 成果物 1 行（上の欄の日付・人・指摘の件数・状態ごとの件数・残り・発注元と開発側の工数）と合計の行 |
| 人ごと | レビュー者ごとの指摘の件数と成果物の数、指摘対応者ごとの担当の件数と残り |
| 全指摘 | 全部の台帳の指摘の行を 1 つの表に（成果物の列を足す。閉じた指摘は灰色の字） |
| 完了と結論 | 成果物ごとの完了の判定・満たしていない条件・回ごとの結論・重要度「高」の件数 |
| 区分と原因 | 区分 × 重要度の件数と、原因ごとの直した件数 |
| 回と工数 | 成果物ごとのレビューと対応の工数と件数（2026-12-24 の形の台帳は回ごとの行と、確認の工数の列も出す） |
| 人ごとの工数 | 人ごとの工数と所属ごとの合計 |
| 品質の指標 | レビューの工数・1 時間あたりの指摘の数・原因の偏り・回答の超過と基準値 |
| 出典と生成 | 読んだ台帳の名前と指紋 |

社内の集計 `_DOC-P15_内部レビューの集計_社内.xlsx`（客先に渡さない）: 内部レビューの回と工数・人ごとの工数、客先の指摘と合わせた品質の指標（内部で取れた割合・打つ手）、社内の指摘（社内の台帳の行）。

- 品質の目標「文書の指摘の残り 0 件」（`management.quality.goals` の例）の測り方は、残りの件数。テストの品質の目標（障害の割合・密度・合格率。全体テスト計画書）とは別の数え方
- WBS とのつながり: L6「内部レビュー」「内部指摘の修正」「客先レビュー」「客先指摘の修正」の `actual_hours: [{round, who, hours}]` を台帳の人ごとの工数に合わせる（道具が前に入れた値を、台帳の今の合計で置き換える。足し算をしないので、同じ台帳を何度取り込んでも、工数を減らして戻しても、台帳の合計と同じになる。入れた値は `review-analysis.yaml` の `wbs_hours` に控え、WBS の値がこれと違えば人が直したと見て、上書きも足し算もせず RV18 で差を知らせる。WBS の Excel には出さない）。客先の 2 作業の日付はレビュー日・起票日・完了日から

**確認と取込**（`tools/review_sheet.py`。共有の場から落とした台帳を `deliverables/_incoming/review/` に置く。手順は doc-import の Skill の `references/review-sheet.md`）:

- 台帳の成果物は、ファイル名の成果物 ID（`レビュー指摘表_DOC-…` か、名前の中の `DOC-…`）か、指摘のシートの「対象の成果物」の（DOC-…）で決める。列は見出しの文字で読む（並べ替え・列の追加があっても読める）
- `check`: 置いた台帳を検査し、台帳・Excel の行・欄を示して一覧にする（`out/intake/review/check.md`）。エラーの台帳は取り込まない

| 記号 | 重さ | 見ること |
|---|---|---|
| RV1 | エラー | 読めない・どの成果物の台帳か分からない・同じ成果物の台帳が 2 つ。（警告）レビュー指摘表を作らない成果物 |
| RV2 | 警告（集計に要る列が無いときはエラー） | 雛形と列がずれている（無い列・客先が足した列。足した列は読まない）・前の形の台帳。**エラー**: 上の欄の見出し（人と工数・日付・結論など）が見つからない |
| RV3 | 警告（下はエラー） | 必須の欄の空き（指摘: No・回・指摘箇所・区分・重要度・指摘内容・レビュー者・状態。上の欄: 対象の版・レビュー日・レビュー者・名前のある人の工数）・条件つき合格なのに残した指摘に対応期限が無い。**エラー**: 名前の無い工数。2026-12-24 の形では、工数のある行の回・種類・氏名・作業の空きと所属の分からない人、回ごとと人ごとの工数の合計の食い違い |
| RV4 | 警告 | 全部の指摘を閉じたのに完了日が無い・完了日があるのに残りや完了の条件が残る・完了・対応しないにしたのに確認日が無い |
| RV5 | 警告 | 対応内容が無いまま N 日（`--days`。省くと基準値の回答の日数。既定 5 日）・回答済などなのに対応内容が無い |
| RV6 | 警告 | 横展開が「有」なのに横展開先が無い |
| RV7 | 警告 | レビュー者・指摘対応者が関係者に無い・側が無い |
| RV8 | 警告 | 指摘箇所が、その成果物の HTML に無い章（先頭の「3-1」や「3 章」）・ID を指す（HTML の無い成果物は見ない） |
| RV9 | 警告 | No の重なり |
| RV10 | 警告 | 日付でない値・数でない値・回が整数でない・一覧に無い値 |
| RV11 | 警告 | 区分「要望」か対応方針「変更管理へ」なのに対応内容に CR の番号が無い・変更管理台帳の原本に無い番号 |
| RV12 | 警告 | 区分「確認の依頼」か対応方針「問合せへ」なのに INQ の番号が無い・問合せの原本に無い番号 |
| RV13 | 警告 | 状態が進んだのに対応方針が無い・「修正する」なのに原因が無い・直して答えたのに反映した版が無い |
| RV14 | 警告 | 重要度「高」が、直した後の確認日（2026-12-24 の形は後の回の記録）の無いまま完了になっている |
| RV17 | エラー（工数が前より少ないとき・前の形の台帳と合わせて数えるときは警告） | 取り込み済みの台帳にある指摘が無い・新しい形へ移した台帳の指摘が、前の形の台帳の別の指摘と同じ番号・今の形を取り込んだ後に前の形へ戻した。途中で移した成果物は、前の形の台帳の分とこの台帳の分の人ごとの内訳を 1 行で出す |
| RV18 | 警告（取込の案だけ） | WBS の工数を人が直していて、台帳の合計と違う（WBS は変えない） |

工数が時間でない値の台帳も **エラー**（RV10）で取り込まない。

- `import`: 取込の案を `out/intake/review/plan.md`・`plan.json`・`pr.md`（PR の本文の節: 件数・残り・確認の指摘）に出す。原本は変えない
  - 集計（取り込める台帳ごとの件数・残り・上の欄の日付と工数）と、完了の判定・品質の指標・打つ手・社内の記録の空き
  - WBS の案: **その台帳の成果物に当たる WBS の行**（`deliverable` が成果物 ID・目録の名前・「名前（…）」）の「内部レビュー」「内部指摘の修正」「客先レビュー」「客先指摘の修正」の L6 だけ。工数は人ごとの時間（社内の台帳は内部の作業に足す）。客先レビュー = 上の欄のレビュー日と起票日の早い方から（残りが 0 件なら遅い方で完了、残りがあればレビュー中）、客先指摘の修正 = 起票日（無ければレビュー日）から（残りが 0 件で完了日があれば完了日で完了）。前の形の台帳は行のレビュー確認日・回答日・完了確認日から。指摘の無い台帳は、レビュー日・完了日・結論がそろっているときだけ客先レビューの完了の案を出す。人が書いた実績・状況は上書きしない（状況が案と違う作業は日付と状況を書かない。工数は無い回・人だけ足す）。**当たる行が 2 本以上（章・機能ごとの行）のときは、どの行に当たるかを台帳から決められないので書かない**（案だけ出す）
  - 対応が要る指摘（閉じていない指摘。19 列の形の台帳では修正依頼だけ: 成果物・No・指摘箇所・指摘内容・レビュー者・指摘対応者・状態）。原本の項目の候補は、該当箇所から根拠を示せるものだけ: 該当箇所の ID がその項目の `id`（その成果物の元の原本を先に）・章の番号が目録でその原本から作る章（文書に無い章は使わない）。根拠の無いものは「—」。原本の直しは人か `/doc-talk`
- `import --apply`: 台帳を成果物のフォルダの `_レビュー/` に置く・社内の記録（`docs/00-project/review-analysis.yaml`）に直す指摘の枠と WBS に入れた工数の控えを足す・全シート集計を作り直す・WBS の「書く」の欄だけを `plan.yaml` に書く（狙った行の他が変わっていないことを読み直して確かめる。確かめられなければ書かない）・WBS を書いたら文書を作り直す・置いた台帳と案を `deliverables/_incoming/done/{日時}/review/` に移す。雛形は変えない
- 共有の場（SharePoint 等）から直接取る道は作っていない（手で落としたファイルを置く前提）
- `uv run python tools/review_sheet.py new OUT.xlsx` で空の台帳を 1 つ作れる

## 全体テスト計画と移行計画（`test-plan.yaml`・`migration-plan.yaml`。2026-12-20 追記）

要件定義チームが書く 2 つの原本（置き場所は `04-plan/`）。テストは V 字で上流から作る: 要件定義で全体テスト計画と総合テスト計画（要件ごとの観点）、基本設計で結合テスト仕様書、詳細設計で単体テスト仕様書（設計チーム）。人が読む形は `tools/plan_docs.py` が組む（各節は「何を決めるか・どう読むか」の文＋方針の文＋表。人が読む面に項目名は出さない）。

| 文書 | ID | 形式 | 原本 | 図 |
|---|---|---|---|---|
| 全体テスト計画書 | DOC-T01 | HTML・PowerPoint（`templates/slides/t01.yaml`） | `test-plan.yaml` の全部 | V 字（`v_model`） |
| 総合テストの観点表 | DOC-T02 | Excel（`tools/test_sheet.py`）・HTML | `test-plan.yaml` の `system_test.viewpoints` と、業務要件・非機能要件 | 無し（要件 × 観点の表） |
| 移行計画書 | DOC-P03 | HTML・PowerPoint（`templates/slides/p03.yaml`） | `migration-plan.yaml` の全部 | 移行の全体像（`migration`）・切り替えのタイムライン（`cutover`） |

- 承認は要件の承認（`req/vN`）で行う（目録の `stage: 要件定義`）。関連の図の列は、確かめる工程の「テスト」「移行」に置く
- 総合テスト計画は 2 つに分けて置く: **方針と要件ごとの観点の数**は全体テスト計画書の最後の章、**観点の全件**は総合テストの観点表（1 行 = 1 つの観点。要件の名前を主に、ID は右の列）
- 記載事項の一覧: `templates/checklists/test-plan.yaml`（`TP:`）・`templates/checklists/migration-plan.yaml`（`MG:`。非機能要求グレード 2018 の移行性 D.* と突き合わせた）。スライドの網羅と spec_check の Z1・Z3 が使う

```yaml
# test-plan.yaml
meta: {title: 全体テスト計画, renders_to: [{doc: DOC-T01, part: "1"}, …, {doc: DOC-T01, part: "5"}, {doc: DOC-T02, part: "1"}]}
policy:
  text: 下の段で見つけられる不具合は下の段で見つける            # テストの全体方針（文）
  principles: [要件の ID で観点をつなぐ]                          # 守ること
levels:                              # テストの段。フェーズの原本のテストの段（単体・内部結合・外部結合・総合・受入）は必須（Z1。「結合テスト」の 1 段は内部結合と外部結合を兼ねるとみなすが、W12 が分けるよう知らせる）。要るときに運用テスト・移行リハーサルを足す
  - name: 単体テスト
    purpose: 部品が詳細設計のとおりに動くか                     # 目的
    scope: 全部品                                                 # 範囲
    pairs_with: 詳細設計             # V 字で対になる工程（フェーズの原本の pairs_with: 単体 → 実装・内部結合 → 詳細設計・外部結合 → 基本設計・総合と受入 → 要件定義。案件で変えてよい）
    owner: 開発側の実装チーム        # 担当（SH の ID でもよい）
    approver: 開発側のテストの責任者 # 任意。結果を承認する人
    entry: 部品を作り終えた          # 入る条件
    exit: 単体テストの合格率 100%    # 出る条件（確かめられる形で）
    gate: ""                         # 出る条件を確かめるフェーズゲート（受入テストは必須）
    period: 2027-06〜08              # 期間（大日程のフェーズ）
    wbs: "4"                         # WBS の作業の番号
    v: true                          # 任意。false で V 字に入れない（移行リハーサルなど）
environments: [{name: 試しの環境, used_by: 内部結合テスト・外部結合テスト・総合テスト, setup: 本番と同じ構成を小さく, owner: 開発側の基盤の担当}]
test_data: [{what: 取引, used_by: 総合テスト, how: 本番の写しを伏せて使う, privacy: 担当者の名前と連絡先を伏せる}]
automation:
  policy: 単体と API は変更ごとに回す
  layers: [{layer: 単体, level: 単体テスト, tools: pytest, scope: 全部品, run: 変更ごと}]   # BDD のループの単体・API・E2E の層
defects:
  policy: ""
  tool: 課題の台帳                   # 起票の場所
  flow: [{step: 起票, who: 見つけた人, what: 台帳に起こす, within: すぐ}]
  severity: [{level: 重大, definition: 業務が止まる, fix_by: 当日, gate_rule: 残っていればフェーズゲートを通さない}]
quality:                             # 品質の目標（障害の割合・テストの合格率・非機能の品質の 3 つ ＋ そのほかの指標）
  policy: 仮の値は結合テストの途中で実績と比べて見直す
  targets: [{level: 単体テスト, metric: 命令の網羅率, target: 80% 以上, basis: "", status: 仮}]   # そのほかの指標。数値は basis（出典）か status: 仮（Z1）
  defect_rate:                       # 障害の割合と密度。開発側が行う単体テストより後の段（内部結合・外部結合・総合。フェーズの原本の actor）の行は必須（Z4。前の版の「結合テスト」の 1 行は内部結合と外部結合を兼ねると読む）
    - {level: 内部結合テスト, rate: 5% 以内, density: 1 機能あたり 1.0 件以内, when_over: 原因を調べて設計の見直しかテストの追加を決める,
       basis: "IPA/SEC「ソフトウェア開発データが語るメッセージ 2015」のテスト検出能率の中央値 約 0.048 件／テストケース", status: 仮}
  counting: []                       # 任意。数え方を変えるとき [{metric, numerator, denominator, unit}]。無ければ既定
                                     # （割合 = 障害の件数 ÷ 実行したテストケースの数、密度 = 障害の件数 ÷ 機能の数）
  pass_rate:                         # テストの合格率（フェーズゲートの判定）
    levels: [内部結合テスト, 外部結合テスト, 総合テスト] # 任意。既定はフェーズの原本の開発側の段（内部結合・外部結合・総合）
    target: 100%                     # 目標
    floor: 95%                       # 最低ライン。下回れば不合格。上回っても業務に影響のある不合格が 1 件でもあれば不合格
    no_impact: [低]                  # 業務に影響の無い不合格と見なす重要度（defects.severity の level。その gate_rule は「通す」側であること）
    count: ""                        # 任意。合格率の数え方（既定: 合格したテストケース ÷ 計画したテストケース。未実行・保留は合格に数えない）
  nonfunctional:                     # 非機能の品質。目標は非機能要件の target を引く（target を書けばそちらを出す）
    - {metric: 画面の応答の時間, req: [NF-10]}             # 総合テストの観点表の行（req が同じ観点）につなぐ
    - {metric: 稼働率, req: [NF-02], note: 稼働率に直すと約 99.7%}
    - {metric: バッチの処理の時間, note: 夜間の処理が無い}   # req が無い = 「要件に無い」と出る。注に理由が無ければ Z4 の警告
    # 画面の応答の時間・バッチの処理の時間・稼働率・計画停止・再開までの時間（RTO）・データを戻せる時点（RPO）の 6 つは、
    # 行が無いと「要件に無い」の行を足して出す（Z4 の警告）
deliverables: [{level: 内部結合テスト, doc: 結合テスト仕様書, made_in: 基本設計, author: 開発側の設計チーム, approver: ""}]
system_test:                         # 総合テスト計画
  policy: システムでやる要件ごとに観点を置く
  approach: [業務の通しで確かめる]   # 進め方
  viewpoints:                        # 観点（1 行 = 1 つの観点。総合テストの観点表の行）
    - {req: [BR-001], label: 受注登録, viewpoint: 受注を登録できるか, method: 注文を入れる, criteria: 受注の一覧に出る, level: 総合テスト, data: ""}
      # label は任意。20 字までの短い名前（WBS の総合テストの L5 に出す。問いの文 viewpoint は WBS の行の note へ）
      # aspect は任意。観点の種類（正常・入力の誤り・境界値・排他の衝突・途中で止まったときの戻し・二重登録・権限）。
      #   criteria は数・画面の表示・データの状態で書く（「正しく動くこと」の形は設計の TC3 で警告。2026-12-21 オーナー指摘「テストも同様だよ！」）
      #   業務ルールのある業務要件は、観点の req に業務要件か、それを指す機能要件の ID を書く（設計の TC1。形は design-docs の schemas.md「テストの点検」）
  not_tested: [{req: NF-44, reason: 目標が未決。決まったら観点を置く}]   # 総合テストで確かめない要件と理由
```

```yaml
# migration-plan.yaml
meta: {title: 移行計画, renders_to: [{doc: DOC-P03, part: "1"}, …, {doc: DOC-P03, part: "5"}]}
policy:
  from: いまの販売管理のパッケージ   # 図の左の枠
  to: 新しい販売管理システム         # 図の右の枠
  approach: 一括                     # 一括 か 段階（Z3）
  parallel_run: なし                 # 並行稼働の有無と期間
  period: 2027-12-25〜2028-01-10     # 移行の期間
  downtime: 2028-01-08 17 時〜01-11 8 時   # 止めてよい時間
  steps: ""                          # 段階のとき、段階の分け方
  text: 年始の休みに一度に切り替える # 方針の文
  reasons: [二重入力を避ける]        # この方式にする理由
targets: [{kind: データ, what: マスタと取引, how: 取り出して変換し取り込む, note: ""}]   # kind はデータ・業務・システム・利用者
data_policy: 件数と金額で突き合わせる
data:                                # 移すデータ（図の左右の箱）。id は設計の移行設計書（DOC-D04）のまとまりが指す（無いと Z5）
  - {id: MP-01, name: 商品マスタ, source: いまのパッケージ, count: "45,000", when: 先に移す, owner: [SH-15],
     transform: 分類の欄を足す, cleansing: 販売をやめた商品は移さない, verify: 件数の突き合わせ}   # クレンジングしないときは「しない」と理由
rehearsals: [{name: 1 回目, date: 2027-11-13〜14, scope: 全データ, purpose: 手順が通るか, criteria: 件数の差の理由が分かる}]
cutover:
  policy: 判断の時刻を 3 つ置く
  steps:                             # 時刻の順（Z3: 前後が逆ならエラー）。図は 1 段に 5 つ
    - {at: "2028-01-08 17:00", what: 受注を止める, who: [SH-06]}
    - {at: "2028-01-08 21:00", what: 取り出しの判断, who: [SH-16], judge: true, criteria: 取り出しが終わった}   # judge は図のひし形
fallback: {policy: "", deadline: "2028-01-10 15:00", conditions: [差が解けない], steps: [{step: "1", who: 開発側, what: いまのパッケージを戻す, within: 4 時間}]}
team:
  roles: [{role: 移行の責任者, who: [SH-06], duty: 続けるか戻すかを判断する}]
  contacts: [{what: 判断の結果, to: 全利用者, means: メール, when: 判断の後 30 分以内}]
risks: [{risk: 取り出しが遅れる, impact: 稼働が遅れる, response: リハーサルで時間を測る, owner: [SH-16]}]
after: [{what: 1 週間の受注と請求, how: 件数を比べる, who: 経理, when: 稼働の 1 週間後}]
```

- 人の列（`owner`・`approver`・`who`・`author`・`to`）は SH の ID でも文字でもよい（ID は呼び名で出す）
- spec_check（Z。PJ 計画 `plan.yaml` がある案件だけ見る）:
  - Z1（警告。`--release req` ではエラー）: 全体テスト計画が無い・記載事項の空き・フェーズの原本のテストの段（単体・内部結合・外部結合・総合・受入）の欠け。（エラー）: 知らない項目・段の名前の無い行。（警告）: 品質の目標に根拠も「仮」も無い
  - Z2（エラー）: 観点が要件の原本に無い ID を指す・確かめない要件が原本に無い。（警告。`--release req` ではエラー）: 観点の無いシステムの要件（システムでやる業務要件と非機能要件の全件を数える）・観点の要件・観点・合否の基準の欠け・確かめない理由が無い
  - Z3（警告。`--release req` ではエラー）: 移行計画が無い・記載事項の空き・判断の段が無い・判断の基準の欠け。（エラー）: 知らない項目・切り替えの時刻の前後が逆。（警告）: 方式が一括でも段階でもない
  - Z4 品質の目標の中身（3 つの節が空かどうかは Z1 の記載事項 7.2〜7.4 が見る。案件の記載事項の写しが古くその項目が無いときは Z4 が言う）。（警告。`--release req` ではエラー）: 障害の割合に結合テスト・総合テストの行が無い・上限に % が無い・合格率の目標か最低ラインに % が無い・業務に影響の無い不合格と見なす重要度が無い。（エラー）: 最低ラインが目標より高い・その重要度が重要度の表に無いか「フェーズゲートを通さない」になっている・非機能の指標が要件の原本に無い ID を指す。（警告）: 密度・根拠の欠け・重要度の表で通す重要度が業務に影響の無い不合格に入っていない・標準の 6 指標の欠け・要件に無い指標に理由が無い・非機能要件でない ID・総合テストの観点の無い指標
- 総合テストの観点表の No（Excel と HTML）は観点の並びの番号で、非機能の品質の表が「No.18」の形で指す
- 全体テスト計画書の品質の目標の節は 4 つ（品質の目標の要約とそのほかの指標・障害の割合と密度・テストの合格率とフェーズゲートの判定・非機能の品質）。PJ 計画書の PJ の目標の表の下には、この要約と全体テスト計画書への参照の 1 文が自動で付く（`plan_docs.quality_note`）
- 移行計画から下（基本設計の移行設計書 DOC-D04・データ移行の対応表 DOC-D10、詳細設計の移行ツール詳細設計書 DOC-D27）は設計チームが書く。形は design-docs の `schemas.md`「移行の設計」、検査は Z5（設計の原本がある案件だけ。`--release spec` ではエラー）
- 手で見るとき: `uv run python tools/plan_docs.py --check [test|migration|migdesign]`（検査）・`uv run python tools/plan_docs.py test`（節を Markdown で出す）
- 見本: 最小の例は `tests/tools/test_plan_docs.py` の `TEST`・`MIG`


## 名前の決まり（業務用語の複合名詞。オーナー指摘 102、2026-12-20 追記）

業務（BP）・業務の区分（`phases`）・機能（FN。種類が帳票・外部IF・データのものも）・画面（`screens` の `name` と `label`）と、
設計の機能・画面・帳票・バッチ・外部 IF の名前、用語集の用語（`term`）は、**業務で使う用語の複合名詞**で付ける。言葉が曖昧にならないため。

| 書かない | 書く |
|---|---|
| 受注の受け付け・受注の確かめ・出荷の指示 | 受注受付・受注確認・出荷指示 |
| 在庫の引き当て・請求の締め・入金の消し込み | 在庫引当・請求締め・入金消込 |
| 契約の単価・与信の限度・医療機関のマスタ | 契約単価・与信限度・医療機関マスタ |
| 注文を受ける・受注を登録する（文） | 受注受付・受注登録 |
| 営業事務による受注の登録 | 受注登録（営業事務） |

- 送り仮名は業務で定着した形に落とす（受け付け → 受付・引き当て → 引当・取り込み → 取込・消し込み → 消込・取り消し → 取消）
- 誰の・どの単位かの補いは、名前の後ろの括弧書きにする（「預託在庫管理（病院ごと）」）
- 名前に使う用語は用語集にあること。新しい複合名詞を作ったら用語集に足す（`status: 候補`。確定は人）。用語集の `avoid` に元の言い方（「出荷の指示」）を書くと、文の中の言い方も T1 で寄せられる
- **説明の文は今の平易な書き方のまま**（`description`・`purpose`・`summary`・`process`・業務フローの `step`・`trigger` など）。複合名詞にするのは名前だけ。ボタンの文言（「受注を登録」）は動作を書く（名前の決まりの外）
- 名前を変えても ID は変えない
- spec_check の **T4（警告）** が、「〜の〜」の言い換え（「A の B」で B が動作の名詞か、A も B も 1 語の名詞）と、文の形（「を」を含む・「する」で終わる）の名前を見つけて案を出す（`tools/naming.py`。`uv run python tools/naming.py 受注の受け付け` で案を確かめられる）。案は機械の推しなので、業務の言葉として通るかを見て決める。「止まった受注の承認」のような句は機械では見ないので、人が「保留受注承認」のような用語にする

### 処理・確認・状態の呼び名（業務の漢語。オーナー指摘 130、2026-12-21 追記）

処理や確認を名詞で呼ぶときと、状態の値は、業務の漢語にする。説明の文そのものは平易なままでよい。

| 書かない | 書く |
|---|---|
| 販売許可の確かめ・与信比べ・与信の比べ | 販売許可確認・与信確認 |
| 契約単価の当てはめ | 契約単価確定・契約単価登録（何をするかで選ぶ） |
| 件数の突き合わせ | 件数照合 |
| 状態「請求した」「出荷した」「締めた」 | 請求確定・出荷確定・締め確定（または〜済） |
| 状態「出荷の指示を送った」「受け取った」「送り中」 | 出荷指示済・受信済・送信中 |

- 状態の値の「済み」は送り仮名なしの「済」にする（出荷済・請求済・承認済）
- 動詞は変えない（「与信を比べ、超えたら保留」「担当が確かめ、記録する」は対象外）
- 対の表と例外（`allow`。外の仕組みが決めた値など。理由をコメントで残す）は `templates/standards/naming.yaml`
- 状態の値を変えると、決定表・状態の遷移・画面の区分の値・テストの期待値・画面の文言まで連鎖する。値は 1 か所で決めて、同じ語をそろえる
- spec_check の **T4.状態**（中。残す理由を書かなければフェーズゲートで止まる）と **T4.文**（低。原本ごとに 1 件）が見る
