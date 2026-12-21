以下2つの機能について設計チームの取込/修正完了したら検討したい


<pasted_content id="3673">
==============================
提案1: 現行資産の解析チーム（最初は現行資産一覧の担当を1つ）
==============================

何を入れるか
- 担当 legacy-analyst（payload/.claude/agents/legacy-analyst.md）: 現行のソース・DDL・画面定義・バッチの置き場を読み、現行資産一覧（原本 docs/01-requirements/00-input/legacy-assets.yaml）を書く。中身の意味（どの業務の何か）と、分からないことの問合せの候補（shared/candidates/legacy-analyst.yaml、id C-LG-NN）までを受け持つ。
- 道具 tools/legacy_scan.py（AI を使わないプログラム）: 現行資産の置き場を歩き、種類（ソース・表・画面・帳票・バッチ・外部 IF）・行数・DDL の表と列・ファイル間の参照（呼び出し・表の読み書き）を数えて、資産一覧の下書きを出す。担当はこの下書きに意味を足す（数えるのは道具、読むのは AI、という分け方）。
- 架空の旧システムの見本: payload/tests/tools/fixtures/legacy-mini/（例: 得意先マスタ・受注・売上の DDL 3〜4 表、バッチ 2 本、画面定義 3 枚程度）。すべて作りもので、実在の会社・製品の名前やコードを使わない。
- 検査: spec_check に、型が migration なのに資産一覧が無い・対応表の old_table / old_field が資産一覧の表と列に無い、を警告で出す記号を足す（例 LG1・LG2。使われていない記号か grep で確かめる）。

なぜ今か
- 0.4.0 で移行の下流（移行設計書・対応表・移行ツール詳細設計書・Z5・WBS の行）がそろった。対応表の左側（old_table・old_field・old_name）は今は人が手で書く前提で、その出どころを確かめる物が無い。上流の資産一覧を作れば、対応表の左側を ID でつなげられる。
- 見積の estimate.py には sizes set 移行データ のように移行の規模を手で入れる口がある。資産一覧の件数（表の数・画面の数・バッチの数）を規模の根拠にできる。
- 同じ日に入った intake.py・review_sheet.py と同じく「置く → 案 → 人が確かめる → 反映」の形に合わせやすい。

方法論
1. 置き場の決め: 現行のソースは案件のリポジトリに入れない（見本 RFP の注記と同じく、本番の原本はリポジトリに置かない）。PM が手元のパスを --source で渡し、legacy_scan.py はそこを読むだけ。資産一覧には相対パス・件数・要約だけを書き、ソースの本文は写さない。
2. 資産一覧の形（req-docs の schemas.md に節「現行資産一覧」を足す）: items に id（LA-NNN）・kind（ソース|表|画面|帳票|バッチ|外部IF）・name・path・size（行数か列数）・tables（読む表・書く表）・calls・business（業務の名前。担当が書く）・note・unknown（分からないこと）。表の行には columns（列名・型・桁）を持たせる。
3. legacy_scan.py: scan --source PATH --write（下書き。既にある行の business・note は消さない）・check（資産一覧と置き場の食い違い）。DDL は CREATE TABLE を正規表現で読む程度から始め、言語ごとの読み方は後で足せる形（拡張子ごとの関数の表）にする。
4. legacy-analyst の定義は migration-planner.md の形（最初に読むもの・読むもの・書くもの・書き方・しないこと・終わりの条件・返し方）に揃える。しないこと: ソースの本文を原本に写さない、個人名や発注元名を書かない、推測で業務の名前を埋めない（unknown に書いて問合せの候補にする）。
5. policy.json の agents に legacy-analyst を足し、書いてよいのは docs/01-requirements/00-input/legacy-assets.yaml と shared/candidates/legacy-analyst.yaml だけにする。
6. req-team の SKILL.md の段 1 に「project_type が migration のときは legacy-analyst も立てる（段の人数の上限 3〜5 人の中で）」を足し、段 4 の migration-planner と、設計チームの data-architect が資産一覧を読むように書く。
7. 次の段（この PR ではやらない）: 現行仕様の復元（legacy-spec.yaml。画面とバッチごとの入力・処理・出力）→ 要件との差分（移す・変える・捨てる）→ 見積の規模への流し込み → req-reviewer の観点「現行資産の網羅」で Maker-Checker。

Claude Code用プロンプト
-----
あなたは SAS-Sasao/growthnow-harness の汎用版を直す担当です。AIマイグレ案件のために「現行資産の解析チーム」の最初の担当を足します。

目的
- project_type が migration の案件で、現行のソース・DDL・画面定義・バッチを読み、現行資産一覧（原本 docs/01-requirements/00-input/legacy-assets.yaml）を作れるようにする。
- 最初は小さな架空の旧システムから資産一覧を出せるところまで。現行仕様の復元・要件との差分・見積への流し込みは次の PR でやる（この PR では backlog に書くだけ）。

まず読むもの（既存の関連物）
- harness.yaml（payloads の sync / template の分け方。version は今 0.4.0）
- payload/project.yaml（project_type）・payload/.claude/hooks/session_start.py（型を表示しているだけ）
- payload/.claude/agents/migration-planner.md（担当の定義の書き方の見本）
- payload/.claude/skills/req-team/SKILL.md（段 1〜5 の担当の立て方）
- payload/.claude/skills/req-docs/references/schemas.md・payload/.claude/skills/design-docs/references/schemas.md の「移行の設計」（migration-mapping.yaml の old_table・old_field）
- payload/tools/mig_design.py（check_mapping）・payload/tools/spec_check.py（検査の足し方と記号）・payload/tools/estimate.py（sizes）
- payload/.claude/hooks/policy.json（担当ごとの書いてよいパス）・payload/.claude/rules/security.md
- docs/runbook.md・docs/changelog.md・docs/backlog.md・docs/lessons.md・payload/.claude/HARNESS.md

作業の手順
1. 上を読み、次を含む計画を出して、私の確認を取ってから実装に入る: 資産一覧の YAML の形（id は LA-NNN）、legacy_scan.py のコマンドと出力、架空の旧システムの中身、spec_check に足す記号（使われていない記号を grep で確かめて選ぶ。例 LG1・LG2）と警告かエラーかの区別、policy.json の変更、req-team の段 1 の変更。
2. 新しいブランチ feat/YYYY-MM-DD-legacy-assets を切る。
3. 架空の旧システムを payload/tests/tools/fixtures/legacy-mini/ に作る（DDL 3〜4 表・バッチ 2 本・画面定義 3 枚程度。会社名・製品名・人名は作りもの）。
4. payload/tools/legacy_scan.py を作る（AI を使わない。scan --source PATH [--write] と check。既にある行の business・note・unknown は上書きしない。ソースの本文は書き出さない）。
5. payload/.claude/agents/legacy-analyst.md を migration-planner.md と同じ節立てで書く（問合せの候補は shared/candidates/legacy-analyst.yaml に C-LG-NN）。
6. policy.json に legacy-analyst の書いてよいパスを足す。req-team の SKILL.md の段 1 に migration のときの立て方を足す。req-docs の schemas.md に「現行資産一覧」の節を足す。
7. spec_check.py に検査を足す: 型が migration で資産一覧が無い（警告。要件の承認 --release req ではエラーにするかは計画で提案）、対応表の old_table・old_field が資産一覧に無い（警告）。
8. テストを足す: payload/tests/tools/test_legacy_scan.py（見本から期待の件数と表・列が出る、--write が人の書いた欄を消さない、本文を写さない）と spec_check の新しい記号のテスト。
9. 既存の検査とテストを通す: uv run pytest（汎用版の tests/ と payload/tests/tools/ の両方）、payload で uv run python tools/spec_check.py、tests/harness の配る範囲の検査（新しいファイルが harness.yaml の sync / template のどちらで配られるか確かめる）。
10. docs を更新する: payload/.claude/HARNESS.md・docs/runbook.md・docs/changelog.md（新しい版の行）・docs/backlog.md（次の段: 現行仕様の復元・要件との差分・見積への流し込み・req-reviewer の観点）。bin/build_docs.py で HTML を作り直す。harness.yaml の version を次の版（例 0.5.0。先に別の PR が上げていればその次）にする。
11. 日本語の Conventional Commits でコミットし、ブランチを push して、PR の説明文を用意する（何を足したか・検査とテストの結果・確かめていないこと・オーナーに決めてほしいこと）。PR は draft で出す。

完了条件
- 架空の旧システムに legacy_scan.py scan を流すと、表・列・画面・バッチ・参照の入った資産一覧の下書きが出る。
- legacy-analyst の定義・policy.json・req-team の段 1・schemas.md がそろい、migration の案件で担当が立つ。
- 新しい検査が見本で期待どおり出て、既存の検査とテストがすべて通る。
- docs・CHANGELOG・harness.yaml の版が更新され、draft の PR が出ている。
</pasted_content id="3673">



<pasted_content id="3673">
==============================
提案2: 移行の照合と現新比較（最初は対応表から照合の SQL を出す）
==============================

何を入れるか
- 道具 tools/mig_verify.py（AI を使わないプログラム）: migration-design.yaml の sets・verify と migration-mapping.yaml の行、エンティティ定義（specs/design/{業務}/entities/EN-NNN.yaml）から、まとまり（MS-NN）ごとの照合の SQL を作る。
・件数: 旧の取り込み用の表と新の表の件数を並べる SQL（対応しない項目や洗い替えのルールで除く行があれば、その条件を注で出す）
・金額の合計: 対応表で金額の属性（型が numeric / integer で、verify の what に「金額」がある対象）の旧と新の合計
・キーの突き合わせ: 旧のキーと新のキーの片方にしか無い行の数（行の中身は出さない）
- 生成物の置き場: tests/migration/verify/{MS-NN}.sql。gen_ddl.py と同じく手で直さないファイルにし、--check で原本と食い違えば 1 を返す。
- 検査: spec_check の Z5 の続きとして、verify の行が指すまとまりに照合の SQL が無い・対応表に金額の属性があるのに verify に金額が無い、を警告にする（例 Z6。使われていない記号か確かめる）。

なぜ今か
- 0.4.0 の Z5 は「全体テスト計画の移行リハーサルの終わりの条件に件数・金額の突き合わせが無い」ことまで見ている（mig_design.py の check_tests）。でも突き合わせを実際に回す物が無いので、条件は文のまま残る。
- 対応表は old_table・old_field → entity・attr を ID で持っているので、SQL は機械的に作れる。AI に毎回書かせると表や列の取り違えが起きやすい所なので、プログラムで出して検査で縛るのが合う。
- 移行ツールの役割に「照合」（TOOL_KINDS）があり、結合テストに kind: 移行 のシナリオもあるので、生成した SQL をその照合のツールと移行リハーサルの段に結び付けられる。

方法論
1. 前提の決め: 旧のデータは抽出の後、新しい PostgreSQL の取り込み用の置き場（例: スキーマ legacy_stage）に読み込まれている前提にする（schemas.md の見本の policy.principles「変換は取り込み用の置き場で行い…」と同じ考え方）。スキーマ名は project.yaml か migration-design.yaml の policy に持たせ、SQL に直書きしない。
2. mig_verify.py のコマンド: gen（全まとまりの SQL を書く）・gen --set MS-01・--check（原本と生成物が合うか）・show（まとまりごとに何を照合するかの一覧）。表名と列名は識別子として引用し、値を SQL の文字列に埋め込まない。
3. 出す SQL は「照合の結果を 1 行 1 項目で返す SELECT」に揃える（項目・旧・新・差）。後で結果を記録するとき、そのまま CSV にできる形にする。
4. 移行ツールとのつなぎ: verify の tool（照合の MIG-NN）を SQL の頭の注に書き、移行ツール詳細設計書の verify の欄と見比べられるようにする。
5. テスト: 見本の対応表とエンティティから期待どおりの SQL が出ること（文字列の比較）。手元に PostgreSQL があるとき（CI か docker）だけ、小さな見本のデータを入れて SQL を流し、差 0 と差ありの両方を確かめる。無ければ skip する。
6. 次の段（この PR ではやらない）: (a) 結果の記録: docs/00-project/ の下に移行リハーサル・並行稼働の回ごとの結果（回・日・まとまり・項目・旧・新・差・合格の基準・判定・承認した役割）を残し、件数と合計だけを書いて行の中身は書かない。(b) 現新比較のテスト: 同じ入力で旧の出力（帳票や CSV）と新の出力を比べる。比べない項目（日時・採番）と許す差を定義に持つ。(c) deploy_gate.py の切り替えの判断に、最後のリハーサルの判定を材料として足す。

Claude Code用プロンプト
-----
あなたは SAS-Sasao/growthnow-harness の汎用版を直す担当です。AIマイグレ案件のために、データ移行の照合の SQL を対応表から作る道具を足します。

目的
- 移行設計書の原本（docs/02-design/08-migration/migration-design.yaml の sets・verify・tools）とデータ移行の対応表（migration-mapping.yaml）とエンティティ定義から、まとまりごとの件数・金額の合計・キーの突き合わせの SQL を機械的に作る。
- 最初は SQL を作るところまで。移行リハーサルと並行稼働の結果の記録・現新比較のテスト・deploy_gate への組み込みは次の PR でやる（この PR では backlog に書くだけ）。

まず読むもの（既存の関連物）
- payload/tools/mig_design.py（SECTIONS・check・check_tests・check_mapping・check_tools。ID の決まり MS・MR・MC・MIG・MAP・MP・EN）
- payload/.claude/skills/design-docs/references/schemas.md の「移行の設計」（3 つの原本の形と見本）
- payload/templates/checklists/migration-design.yaml（W.7 検証の方法）
- payload/tools/gen_ddl.py（エンティティ定義から PostgreSQL を作る書き方・--check の形・生成物を手で直させない決め）
- payload/.claude/hooks/policy.json（generated）・payload/tools/spec_check.py（Z5 の呼び方と記号）
- payload/tools/data_model.py（エンティティの読み方）・payload/tests/tools/test_mig_design.py・test_gen_ddl.py
- payload/.claude/rules/tech-stack.md（RDB は PostgreSQL）・payload/.claude/rules/security.md
- docs/runbook.md・docs/changelog.md・docs/backlog.md・payload/.claude/HARNESS.md

作業の手順
1. 上を読み、次を含む計画を出して、私の確認を取ってから実装に入る: 取り込み用の置き場のスキーマ名をどこに持つか、生成物の置き場（例 tests/migration/verify/{MS-NN}.sql）と harness.yaml での配り方、SQL の形（1 行 1 項目で 項目・旧・新・差）、金額の属性の見分け方、spec_check に足す記号（使われていない記号を grep で確かめて選ぶ。例 Z6）と警告にする条件、policy.json の generated への追加。
2. 新しいブランチ feat/YYYY-MM-DD-mig-verify を切る。
3. payload/tools/mig_verify.py を作る（AI を使わない。gen・gen --set・--check・show。識別子は引用し、値を SQL の文字列に埋め込まない。SQL の頭に、まとまり・照合の移行ツール・合格の基準を注で書く）。
4. policy.json の generated に生成物のパスを足し、手で直すと hooks が止めるようにする。
5. spec_check.py に検査を足す: verify が指すまとまりに照合の SQL が無い、対応表に金額の属性があるのに verify に金額が無い（どちらも警告。設計の承認でエラーにするかは計画で提案）。
6. テストを足す: payload/tests/tools/test_mig_verify.py（見本の原本から期待の SQL が出る・--check が食い違いを見つける・識別子の引用）。PostgreSQL がある環境だけ小さな見本のデータで SQL を流し、差 0 と差ありを確かめる（無ければ skip）。
7. 既存の検査とテストを通す: uv run pytest（汎用版の tests/ と payload/tests/tools/ の両方）、payload で uv run python tools/spec_check.py、tests/harness の配る範囲の検査。
8. docs を更新する: design-docs の schemas.md（照合の SQL の節）・payload/.claude/HARNESS.md・docs/runbook.md・docs/changelog.md・docs/backlog.md（次の段: 結果の記録・現新比較・deploy_gate）。bin/build_docs.py で HTML を作り直す。harness.yaml の version を次の版（例 0.5.0。先に別の PR が上げていればその次）にする。
9. 日本語の Conventional Commits でコミットし、ブランチを push して、PR の説明文を用意する（何を足したか・検査とテストの結果・確かめていないこと・オーナーに決めてほしいこと）。PR は draft で出す。

完了条件
- 見本の移行設計と対応表から、まとまりごとに件数・金額の合計・キーの突き合わせの SQL が出て、--check が原本との食い違いを見つける。
- 生成物は hooks で手で直せず、新しい検査が見本で期待どおり出る。
- 既存の検査とテストがすべて通り、docs・CHANGELOG・harness.yaml の版が更新され、draft の PR が出ている。
</pasted_content id="3673">
