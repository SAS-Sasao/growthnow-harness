#!/usr/bin/env python3
"""spec_check — 要件・設計・仕様の検査（AI を使わないプログラム）。

警告の重さ（オーナー承認 2026-12-22。tools/check_levels.py）: 下の各検査の「警告」は、番号ごとの優先度
（templates/standards/check-levels.yaml の高・中・低）で重さが決まる。
  高 = 作業中は警告・フェーズゲート（--release req / spec）はエラー / 中 = 作業中は警告・フェーズゲートは
  docs/00-project/check-waivers.yaml に残す理由を書いたものだけ通す / 低 = 情報（止めない）
  中は、ゲートの記録（docs/00-project/gate-log.yaml。--record-gate）に 2 回残るか、直した後に再び出ると高に格上げする。
  C3 残す理由の形の誤り / C4 期限切れ / C5 ゲートの記録の形の誤り（エラー）/ C6 ゲートの記録がまだ無い（情報）

見るもの:
  R  要件のつながり（RFP の行き先・業務要件 ⇔ システム要件）
  A  問合せの候補（設計に要る項目の欠け・曖昧な言葉）
  T  用語。T4 名前の決まり（業務・業務の区分・機能・画面・帳票・バッチ・外部 IF の名前が業務用語の複合名詞でない。T4.状態 状態の値・T4.文 文の中の呼び名が和語。
     「受注の受け付け」の形・文の形。tools/naming.py。警告）
  D  設計書のつながり。詳細設計書の中身（オーナー 2026-12-20）: D4 画面詳細設計書（項目・動き・メッセージ）/
     D5 IF 詳細設計書（項目の対応・エラー・再送）/ D6 結合テスト（シナリオ・パターン・期待値・IF の網羅）/
     D7 機能詳細設計書・バッチ詳細設計書（入力・処理・出力・失敗の扱い）/
     D8 業務ごとの基本設計書の分け方（業務に入らず共通に落ちる機能・画面）/
     データ設計の標準（templates/standards/data.yaml。tools/data_std.py。オーナー指摘 2026-12-21）: D9 共通カラム / D10 履歴の持ち方 /
     D11 エンティティの名前（「の」はエラー・ヘッダと明細の名前・D11.物理名 テーブルの物理名の決まり）/ D12 網羅（概念のエンティティ・業務の状態 → 状態の列）/
     D13 正規化（繰り返しの列・マスタの属性の写し）/ D14 ER（主キー・外部キーの先・孤立）/ D15 規模の目安 / D25 時期で変わる値（税率・単価など）を持つマスタの適用期間。
     D26 任意の欄の書き忘れと食い違い（モジュールの container・方式の http_api。一部のモジュールだけの container はエラー）。
     D33 伝票がマスタを指すのに、その時点の値を残すか今の値を出すかの決めが無い（知らせ）・決めの書き方の誤り（エラー）/
     D34 残すと決めた値を、画面・帳票・連携・API が今のマスタから出している（tools/master_values.py。決めの無い所には効かない）。
     形の誤りはエラー、ほかは警告 /
     D16〜D18（オーナー指摘 2026-12-21。tools/func_design.py）: D16 異常とデータの保護（方式設計書のトランザクションの境界・
     排他（楽観ロックか悲観ロックか）・途中で止まったとき・バッチの再開・二重登録の防止）/ D17 画面の入出力（検索条件が
     番号 1 つだけ・日付の範囲が無い・一覧の列・並び順・件数・呼ぶ API）/ D18 業務ごとの機能仕様（言葉の説明）と
     機能ごとのバックエンドの処理（検査 → 業務ルール → 計算 → 更新 → 外部 IF → 返す・トランザクションの範囲・保護の方式）/
     D19〜D21（オーナー指摘 2026-12-21。tools/design_trace.py）: D19 要件が設計の部品に落ちていない / D20 落とし込みが粗い
     （要件の入出力の項目・例外が設計に無い・要件の文を写しただけ）/ D21 機能ごとの実装できるかの点検（型・入力の検査・
     決定表の中身・エラー・API の要求と応答・権限。API と機能の入力の必須・行数・上限・選べる値の一致は重さが中）。
     D22（2026-12-21 設計の独立レビュー。tools/design_conflicts.py）: 同じ機能を受け持つ機能・バッチ・結合テストの食い違い
     （同じエラーコードで違う状態にする・トランザクションの単位が違う）と、段の排他のやり方が引く DP の決めに無い・「待つ」のに行を取らない・
     DP が出すエラーのコードなのにその DP を引かない（警告）
     汎用版 0.4.3: 削除にした機能要件は置き換え先を見る（D19）・要件の例外は 1 件ずつ語で当てる（D20）
     設計の文とデータ（汎用版 0.4.3。tools/data_std.py の check_refs）: D18 機能の段・バッチの手順・方式の異常とデータの保護に出る
     「〜の表」（警告）「〜の記録」（警告）がエンティティに無い・段の entity が無い・「シーケンス」「採番」と書いた番号に
     番号の採り方が無い・CRUD の注記で表を先送りしている / D23 状態の遷移の行き止まり・システムが送り直しを続けて人が止められない（終わりでない状態から人が動かす遷移が無い）・決定表の then の状態と理由が遷移と合わない（警告）/ D24 操作した人の列が利用者でなく社員などを指し、理由が無い（警告）
  LG 現行の引き継ぎ（tools/legacy.py。/mig-team）: LG1 現行資産の行に業務の名前も unknown も無い / LG2 原本にソースの本文の行が写っている / LG3 現行仕様書の根拠の誤り / LG4 復元の対象の資産に根拠の行も復元しない理由も無い / LG5 原本にパスワード・接続文字列・鍵らしい文字列
  MG 現行の引き継ぎの対応（tools/mig_check.py）: MG1 トレーサビリティマトリックス — 現行仕様書の機能に対応の行が無い・区分が未決（件数）・踏襲と変更に新しい要件が無い・廃止に理由か決定が無い・指す ID が原本に無い（エラー）
  G  Gherkin（構文・タグ・要件ごとのシナリオ）
  U  単体テスト仕様の網羅と、テストとの対応
  TC テストの側の点検（tools/test_trace.py。オーナー指摘 2026-12-21「テストも同様だよ！」。設計の原本 functions.yaml がある案件だけ）:
     TC1 確かめるテストの段の抜け（結合テストで通らない機能・画面・API・バッチ / 単体テストの無い機能〔単体テストの仕様を書き始めた後〕/
     総合テストの観点の無い業務ルールの業務要件 / どのテストでも確かめない業務の状態の移り）/
     TC2 異常系と境界値の抜け（入力の誤り・境界値・排他の衝突・途中で止まったときの戻し・二重登録・権限のうち部品に要るもの・
     機能のエラーのコード・データの保護〔DP〕と方式の横断の排他と異常時の戻し。決めそのものの無さは D16・D21 が言う）/
     TC3 実行できる書き方か（前提のデータ・入力の値・「正しく動くこと」の形の期待と合否の基準・データを書く機能の DB の状態の期待・
     外部 IF の外への送りの期待・単体テストの呼ぶ所）。どれも警告。知らない観点の種類はエラー（TC2）
     TC4 回答待ちのテスト（期待値が回答待ちなのに pending が無い・pending の問合せが無いか回答済・回答待ちの一覧）/
     TC5 同じ決定表の規則を引く単体テストどうしの期待する状態の食い違い / TC6 結合テストの期待するエラーが通る機能・API・バッチの
     errors に無い・バッチだけにある（TC4〜TC6 の重さは中か低。汎用版 0.4.3）
  LV テストの段ごとのシナリオの網羅（tools/level_cover.py。結合テストは内部結合と外部結合に分ける）:
     LV1 内部結合（画面の遷移・業務フローの機能の受け渡し）/ LV2 外部結合（外部 IF ごとのシナリオと要る観点・相手と環境）/
     LV3 総合（業務フロー・終わり・総合テストの観点）/ LV4 Gherkin の段のタグ（@外部結合・@総合）と仕様の段の食い違い
  U  単体テストと実装の側: U1 パターンの不足 / U2 出どころ・期待値 / U7 ケースの題（checks.unit_case_title） / 以下は --build だけ: U3 UT とテストの対応（テストの抜けは、凍結して確定した feature の分だけ） /
     U4 契約のテストの飛ばし・除外・収集の失敗・失敗（tools/contract_tests.py）/ U5 確定の一覧との食い違い /
     U6 確定の一覧に無い契約のテスト（tools/test_lock.py。一覧が 1 つでもあればエラー。汎用版 0.7.12）
  M  原本の YAML の置き場所と meta（どの文書の元か。docs/documents.yaml）
  C  決定の記録（docs/00-project/decisions.yaml）
  B  問合せ・未決と、それを指す行の対応が両方向でそろっているか（tools/inquiries.py link でそろう）/ B2 概要の無い問合せ
  BO 業務全体図: BO1 呼び名・外部 IF の相手と向き・渡すものが原本に無い（図の下の注記と同じ判定）
  X  様式（templates/public/・docs/templates/）と対応表（documents.yaml・docs/templates/templates.yaml）の食い違い
  L  選択肢（docs/lists.yaml）: 原本の YAML の値が一覧に無い（Excel のプルダウンで選べない値になる）
  N  成果物 ID（目録の id）: 形が DOC-{工程}{番号}[-{様式}] でない・重複する（目録の legend）/
     N3 生成した成果物一覧（DOC-X01）で作成する顧客提示の成果物と、成果物定義書（DOC-X04）の一覧表の成果物が食い違う（エラー。
     render.py で作り直す） / N4 成果物定義書の記載の定義（docs/00-project/deliverable-definitions.yaml）が目録に無い成果物・章を指す、
     形が違う（エラー）、定義書に載る成果物の章に定義が無い（警告）
     N5 客先向けの生成物に社内の語がある（語は templates/standards/customer-words.yaml と、案件の tailoring.yaml の words。目録の向き先が社内の文書と内部管理は見ない。
     PR の CI で、その PR が足した語はエラー。案件の同期の枝では警告）
     N7 成果物の関連の図の更新漏れ: 図に箱が出るのに線が 1 本も無い文書・相手の箱も理由（map_reason）も無い map: false（エラー。
     tools/map_lint.py。統括 2026-12-25）
  F  図: HTML の文書の章に figures（図）も no_figure（図が要らない理由）も無い・知らない図の種類
     （図で見せる層 ＋ 表で押さえる詳細の層。tools/diagrams.py の KINDS）
  P  業務の流れ（processes の flow）: P1 開始から辿れない・終了へ着かない・分かれ目の出口が 2 本未満・行き先が無い・
     画面や自動の手順に機能（fn）が無い・手順の業務の区分（phase）が phases に無い / P2 誰が（actor）・きっかけ（trigger）・終わり（outcomes）・業務の区分（phases）が分からない /
     P3 状態遷移図の材料（推した普段の流れ・30 字を超える矢印の字・段階に分けた対象・関わる機能の空き。優先度は低で、ゲートでも止めない）・業務どうしの食い違い（優先度は中）と形（線が箱や字にかかる・矢印の数が遷移の数と違う。エラー）
  S  図の短い名前（label）: 20 字を超える・40 字を超える文に label が無い（図の箱が大きくなる）。業務フローの手順は 20 字を超えて label が無いとエラー
  V  想定の画面（functional-requirements の screens）: V1 画面が原本に無い機能・人・業務・遷移先（to）を指す / V2 人が画面で使う機能がどの画面にも無い・screens が無い（--release req ではエラー）/
     V3 種類「画面」の機能要件が残っている（画面は画面一覧に一本化。移す案を出す）・共通の画面（templates/checklists/common-screens.yaml）が画面一覧に無い /
     V4 アプリとして要る機能（templates/checklists/common-functions.yaml。パスワードの再設定・ロック・ログアウト・一覧の出力・
     同時の更新 など）が機能要件・画面・非機能要件に無い・除外（functions_excluded）に理由が無い（警告。オーナー指摘 2026-12-20 夕）。
     V5 画面を持たない機能要件（種類が 外部IF・データ のほか）に、画面の代わりの種類（no_screen）が無い（TBD を含む。警告。画面一覧があるときだけ） /
     V6 全員が使う画面（ログイン・メニュー・パスワード・エラー・ヘルプ）に社内の役割が 1 つか 2 つだけ無い・設計の画面の権限の役割が要件の使う人に無い（警告） /
     V3・V4 の抜けは tools/common_check.py propose で問合せの候補（種類「提案」）にでき、出した提案の状態も添える
  J  大日程（plan の master_schedule）: J1 始めが終わりより後・WBS に無いフェーズ / J2 表の範囲の外・TBD に問合せが無い
  W  詳細な WBS（plan の wbs）: W1 フェーズ・タスクが無い・schedule に無いフェーズ・日付の前後が逆 /
     W2 担当・成果物・予定の日付が無い・状況と実績が合わない・schedule の下の段と二重・フェーズの期間の外
     W3 Excel のチーム・担当者に出す呼び名が 8 字を超える（stakeholders.yaml の abbr に略した呼び名を書く）/
     W4 L1〜L5 の名前が長く、Excel の L6 の列を広げた（原本に短い名前 label を書く）/
     W7 成果物の行の文書 ID・章の範囲が目録に無い / W8 作らない（廃止の）文書の行 / W9 作成が終わったのに生成したファイルが無い /
     W10 章で分けた行が 3 行より多い・要件定義の文書を章の連続した範囲で重ならず全部の章を覆う形に分けていない / W11 業務・サブシステムで分かれる文書の行とファイルが 1 対 1 でない /
     W5 作業の前後関係（tools/wbs_deps.py。オーナー指摘 110）: 先に終わるはずの行の予定の終了が後の行の予定の開始より後・輪・
     after の ID が無い・同じ key の行が 2 つ・L6 の作業の並びや日付が逆（エラー）/ 同じ領域で後の行が先の行より上（警告）。
     先行は人が書いた after と、文書の目録の feeds・フェーズゲート・設計の CRUD と機能要件のデータ・テストの段から導いた先行（全部のフェーズ）/
     W6 同じフェーズ・同じ業務に人が書いた行と wbs_plan が作った行の両方がある（二重に数えている疑い。警告）
  K  費用（estimate の costs）: K1 単価 × 数量と金額が合わない・月額や年額に根拠が無い・為替の前提が無い・仮のままフェーズゲート /
     見積の算出（tools/estimate.py の節）: K2 単金の無い役割 / K3 作業日数の無い作業の種類・WBS の L1・L6 と突き合わない /
     K4 見積の前提の規模（画面数・機能数など）が画面一覧・機能要件の件数と食い違う・承認の後に増えたときの扱いの文が無い /
     K5 客先向けの文書（見積の原本の客先に出る文・deliverables/ の社内向けでない生成物）に単金が出ている
  H  サブシステム（要件の architecture.yaml の subsystems。tools/subsystems.py）: H1 定義があるのに割り当て（subsystem）の無い機能要件・画面 /
     H2 定義に無いサブシステムを指す行・定義が無いのに subsystem を持つ行・「共通」とサブシステムの両方を指す行（どれも警告）/
     H3 定義の形（ID の形・重複・空はエラー。名前・範囲・持ち主の欠け・知らない業務・つながりの先は警告）
  O  PJ の目標と運営（plan の project_goals・management。tools/pj_manage.py）: O1 PJ の目標と達成基準が無い・目標・達成の基準・測り方の無い行（エラー）、
     測る時が無い・納期・範囲・品質・費用の観点の欠け・TBD（警告）/
     O2 PJ の運営が無い・PJ 運営の記載事項（templates/checklists/pj-management.yaml）の空き（警告）・知らない節の名前（エラー）
     O3 開発計画（plan の development）が無い・開発の方針の空き（templates/checklists/dev-plan.yaml）・書いた工程と環境が大日程のフェーズ・インフラ方針の環境と食い違う（警告）・知らない節の名前（エラー）
  PK PJ 開始前の取り決め（docs/00-project/kickoff.yaml。tools/kickoff.py。問いは templates/checklists/pj-kickoff.yaml）。原本がある案件だけ見る:
     PK1 未記入（未定・TBD も）・値の形・相手と日の無い合意・期限の無い未合意・中身の無い対象外の理由・決める人に名前も部署も無い・原本が読めない /
     PK2 合意の期限を過ぎた未合意 / PK3 値を読む原本が無い（どれも警告。--release でエラー）/
     PK4 社内だけの値（利益率・リスク費・予備費の金額や率）が値付けの語と同じ行で客先向けの文書に出る（エラー。語だけ PK4.語・金額だけ PK4.値 は警告）/
     PK5 アジャイルなのに契約前の確認の 9 項目の結果が済でない（警告。--release でエラー）/
     PK6 公開のリポジトリに架空の印（meta.names: fictional）の無い参画者の名前（エラー）/ PK7 決める人・窓口の名前が無いか伏せ字（警告）
  Z  要件定義チームが作るテストと移行の計画（test-plan・migration-plan。tools/plan_docs.py）。PJ 計画（plan.yaml）がある案件だけ見る:
     Z1 全体テスト計画が無い・記載事項（templates/checklists/test-plan.yaml）の空き・単体・結合・総合・受入の段の欠け（警告）・
     知らない項目・段の名前の無い行（エラー）・品質の目標の数値に根拠も「仮」も無い（警告）/
     Z2 総合テストの観点が要件の原本に無い ID を指す（エラー）・観点の無いシステムの要件・観点の要件・観点・合否の基準の欠け・
     確かめない理由の無い行（警告）/
     Z3 移行計画が無い・記載事項（templates/checklists/migration-plan.yaml）の空き・判断の段とその基準の欠け（警告）・
     切り替えの時刻の前後が逆・知らない項目（エラー）・方式が一括でも段階でもない（警告）
  DM データモデル（概念）（要件の data-model.yaml。tools/data_model.py。オーナー指示 2026-12-20）: DM1 形（ID の形・重複・名前・知らない主題領域・
     業務はエラー。種類・区分・多重度が決まった語でない・主題領域が無い・関連の相手が空は警告。--release req で原本が無いとエラー）/
     DM2 どの業務も使わず根拠の要件も無いエンティティ（警告）・使う業務・作る業務の無いエンティティ・
     どのエンティティも使わない業務（警告）/ DM3 ほかのエンティティとの関連が 1 本も無いエンティティ（警告）。関連の相手が無いのは Y3（エラー） /
     Z4 品質の目標の中身（案件の記載事項の写しが古いときは、3 つの節が無いことも）: 障害の割合に結合・総合の段の行が無い・上限に % が無い・合格率の目標か最低ラインの % が無い・
     業務に影響の無い不合格と見なす重要度が無い（警告）・最低ラインが目標より高い・
     その重要度が重要度の表に無いか「フェーズゲートを通さない」になっている・非機能の指標が要件の原本に無い ID を指す（エラー）・
     密度・根拠の欠け・標準の非機能の指標（画面の応答・バッチ・稼働率・計画停止・RTO・RPO）の欠け・要件に無い指標・
     総合テストの観点の無い指標（警告）/
     Z5 移行設計（docs/02-design/08-migration/。tools/mig_design.py）: 原本が無い（ほかの設計の原本があるとき警告）・
     移行計画のデータの行に ID（MP-NN）が無いか、受け持つ移行のまとまりが無い・まとまりに件数の見込みか抽出・変換・投入・照合のツールが無い・
     検証か切り戻しが無い・対応表に行き先も対応しない理由も無い行・移行ツールの設計の欠け（警告）・
     知らない ID（移行計画・エンティティ・属性・まとまり・ルール・コード・ツール）・移行ツールの役割が 4 つのどれでもない（エラー）・
     全体テスト計画に移行リハーサルの段が無い・移行ツールを通す結合テストのシナリオ（migration）が無い（警告）・
     方式やリハーサルの回数が移行計画と違う・エンティティの必須の属性に対応表の行が無い・移行リハーサルの終わりの条件に件数・金額が無い（警告）
  UI 画面の型と共通部品（オーナー指摘 2026-12-24。原本は docs/02-design/02-screens/ui-parts.yaml。tools/common_scan.py）:
     UI1 型が無い・区画が型に無い / UI2 共通メッセージの場面に文言を書いている・無い ref（エラー）/ UI3 一覧の上限と API の件数・並べ替えの引数 /
     UI4 呼ぶ API の共通のエラーの扱い / UI5 操作の帯と取り返せない操作の確認 / UI6 差し込みの書き方 / UI7 区分の値の写し /
     UI8 戻ると語尾の言い方 / UI10 共通の候補（common-candidates.yaml）の採否と理由 /
     UI11 実装（src/web）で部品の元の道具を直接使う・社内向けと社外向けの読み込み（エラー）。共通の置き場（src/web/shared）と
     部品の見本の画面が無いことは、--build（--release なし）だけで言う（凍結の後の実装で作るので、凍結の検査では求めない）/ UI12 部品ごとの使いやすさの決まり /
     UI13 色と寸法のトークンと文字の対比（切れた参照はエラー）/ UI14 廃止の型・部品・共通メッセージを使う / UI15 目視の決め事の件数。
     UI9 は欠番（Y5 が受け持つ）
  E  文書の作り（目録）: E1 目的（purpose）か読む人（readers）が無い（冒頭の「この文書について」が書けない）/
     E2 HTML の章に冒頭の文（lead）が無い（表だけ・図だけの章になる）/ E3 feeds の行き先が目録に無い /
     E4 改版の記録（docs/00-project/revisions.yaml）が読めない・形が違う（エラー。全文書の改版履歴が空になるため）/
        2 版目からの改訂の種別（内容・誤字・体裁）か承認者か改版者か改版した所かレビュー者が無い・内容の改訂を発注元が承認していない・誤字・体裁だけの版に行や数字の差がある
        （作業中は警告・フェーズゲートはエラー。--gate-name を渡すと、その版の記録が無いことも出す）/
        改版者かレビュー者が参画者の ID でない・ID が参画者の表に無い（いつもエラー）
  Y  YAML と ID: Y1 YAML が読めない / Y2 同じ ID（同じファイルの中も）・同じ名前のファイルが 2 つ / Y3 指す ID が無い /
     Y4 生きている行が削除にした行（status: 削除）を指す（警告。履歴の項目と決定の記録は見ない）/
     Y6 参照の項目の値が ID の形でない（SC-01a・SC01・SC－01・sc-01。どの検査も読まないので警告）/
     Y5 流れの書き方（{…}・[…]）で、引用符の無い値がカンマで切れている（{text: 1,000 件} は「1」になる。エラー。
     project.yaml・docs/・specs/ の YAML の全部）/
     Y7 キーが引用符の無い true・false（前の版の道具が yes・no・on・off のキーを書き換えて保存した見込み。警告。原本は書き換えない）
  I  インフラ（tools/infra_docs.py。オーナー指示 2026-12-20）: I1 インフラ方針書（要件の infra-policy.yaml）が無い・記載事項
     （templates/checklists/infra-policy.yaml）の空き・セキュリティの観点（認証・権限・暗号・ネットワーク・ログ）の欠け・環境の欄の欠け
     （警告）、方針の行に項目・方針が無い・知らないデプロイのモード・無い環境を指す（エラー）/
     I2 インフラ設計書（設計の infra-design.yaml）が無い・節が空・行の欄の欠け（警告）、
     無い環境を指す・知らないデプロイのモード（エラー）/ I3 方針と設計の環境の食い違い（警告）、
     設計の行が当てる構成図の区画・通信の流れ・要素が方針に無い（エラー）/ I4 クラウドの構成図の原本（方針の cloud・components・flows）
     が無い・提供元が無い（警告）、ID の重なり・知らない区画・無い要素を指す流れ（エラー。tools/cloud_figure.py。
     オーナー指示 2026-12-21）/ I5 構成図の要素の技術が根拠の方式（AR）の挙げる技術と違う・方式設計か技術スタックのクラウドが構成図の
     提供元と違う（警告）
  TF 技術の組と置き場所（tools/tech_fit.py が fit の欄を読む。表は templates/standards/tech-fit.yaml）: TF1 設計で確定した技術が置き場所で使えない・
     fit の誤りか抜け（警告。--release spec でエラー。部分の凍結でも）/ TF2 要件の案の同じ物・照らした組の数と条件つき・未確認の名前（情報）。凍結の時は、全部の行の扱いを 1 行ずつ
  TR テスト結果報告書（tools/stage_report.py。原本は docs/00-project/test-results.yaml）: 番号の意味は道具の説明にある
  OM 運用保守の原本（tools/ops_docs.py。原本は docs/03-operations/）: 同上
  DU 文書を書く時期（tools/doc_due.py）: DU1 目録に due のある文書が、作るフェーズの実施中に無い（警告）・終わるときに無い（エラー）

使い方:
  python tools/spec_check.py                 # 在るものだけ検査する
  python tools/spec_check.py --ready design  # 設計チームの入口: 要件定義が一通りできているか（tools/req_ready.py。足りなければ 1）
  python tools/spec_check.py --release req   # 要件のタグ（req/vN。任意。客先の承認の記録を残したいときに打つ）を打てるか
  python tools/spec_check.py --release spec  # 設計のタグ（spec/vN）を打てるか
  python tools/spec_check.py --release spec --features sales/order   # 部分の凍結: その feature に関わる指摘だけで止める
                                                                    # （tools/freeze_scope.py）
  python tools/spec_check.py --release spec --record-gate spec/v1   # 通ったゲートに残る中の警告を記録する（承認の前にコミット）
  python tools/spec_check.py --json          # hooks 用
終了コード: エラーが 1 件でもあれば 1。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata
import zipfile
from typing import NamedTuple
from xml.etree import ElementTree

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import deliverable_paths as DP  # noqa: E402
import render_forms  # noqa: E402
import state_fig  # noqa: E402  （状態遷移図の組み立てと配置。スライド・HTML と同じ）
import req_model  # noqa: E402  （機能要件 → 業務・画面の遷移・共通の画面の点検。文書と同じ判定）
import screen_table  # noqa: E402  （画面が無ければ理由を書く種類。画面と使う人の表と同じ決まり）
import source_yaml as yaml  # noqa: E402
import subsystems  # noqa: E402  （サブシステムごとに分けて作るときの割り当て。文書と同じ判定）
import revisions  # noqa: E402  （改版の記録。文書と同じ読み方）
import naming  # noqa: E402  （名前の決まり。オーナー指摘 102）
import legacy  # noqa: E402  （現行の引き継ぎの原本の検査。LG1〜LG5）
import mig_check  # noqa: E402  （現行の引き継ぎの対応の原本の検査。MG1）
import master_values  # noqa: E402  （伝票に残す時点の値と、今のマスタから引く値の決め。D33・D34）
import data_std  # noqa: E402  （データ設計の標準。D9〜D15・D25。オーナー指摘 2026-12-21）
import common_scan  # noqa: E402  （画面の型と共通部品。UI1〜UI15。オーナー指摘 2026-12-24）
import unit_title  # noqa: E402  （単体テストのケースの題の決まり。仕様書の冊の分け方もここ）
import check_levels  # noqa: E402  （警告の優先度・残す理由・ゲートの記録と格上げ。オーナー承認 2026-12-22）

# 参照として読む ID の形（定義は tools/id_shapes.py の 1 か所。桁は決めない。無い ID は Y3 が見つける）
ID_KINDS = id_shapes.CHECKED_KINDS
ID_RE = id_shapes.REF_RE
# 外部キーとして ID を持つ項目の名前
REF_KEYS = {
    "to", "source", "requests", "target_roles", "process", "context", "blocks", "reflected_to",
    "br", "fn", "screens", "apis", "batches", "rules", "module", "terms", "nf", "next",
    "inquiry", "question", "depends_on", "x-fn", "decided_by", "affects", "basis", "supersedes",
    "interfaces", "area", "concept",   # area: データモデル（概念）の主題領域 / concept: 設計のエンティティの元の概念のエンティティ
}
# 用語・曖昧な言葉を見る本文の項目（RFP の写し・要望の原文・問合せは対象外）
TEXT_KEYS = {
    "title", "purpose", "problem", "change", "description", "requirement", "name", "rules",
    "inputs", "outputs", "input", "output", "process", "exceptions", "then", "when", "continuity",
    "as_is", "to_be",
}
SKIP_TEXT_FILES = {"rfp-items.yaml", "requests.yaml", "intake.yaml", "inquiries.yaml", "glossary.yaml"}
# 地の文を書かず ID だけを書く項目。ID を 1 つも含まない値は Y6（ほかの項目は、ID の書き損じに見える値だけ）
ID_ONLY_KEYS = {"apis", "batches", "br", "depends_on", "fn", "inquiry", "interfaces", "module", "nf", "reflected_to", "requests",
                "screens", "supersedes", "target_roles", "terms", "x-fn"}
ALWAYS_EXISTS = {"BR-000"}
REQ_DIR = "docs/01-requirements"
DESIGN_DIR = "docs/02-design"
OPS_DIR = "docs/03-operations"   # 運用保守の原本（tools/ops_docs.py）
DECISIONS = "docs/00-project/decisions.yaml"
CATALOG = "docs/documents.yaml"
CANDIDATES = "docs/01-requirements/shared/candidates/"
QUOTE_RE = re.compile(r"「[^「」]*」")
# 設計の側で、要件の ID を引き継いで広げるファイル（新しい ID だけを定義として数える）
NOT_RENDERED = {"build-definition.yaml", "program-map.yaml", "coding-standard.yaml"}   # どの文書の元でもない原本（道具が読む定義。tools/stacks・tools/program_scan.py・tools/coding_std.py）。meta を求めない
EXTENDS = {"functions.yaml", "tech-stack.yaml", "architecture.yaml"}
DONE_INQ = {"回答済", "反映済", "仮置き"}   # 比べる前に naming.sumi で前の「済み」をそろえる


class Report:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, level: str, code: str, where: str, msg: str) -> None:
        # 番号の「.名前」は、同じ番号の中で重さの違う出し方（check-levels.yaml の行）
        self.items.append({"level": level, "code": code.split(".")[0], "rule": code, "where": where, "msg": msg})

    def err(self, code, where, msg):
        self.add("error", code, where, msg)

    def warn(self, code, where, msg):
        self.add("warn", code, where, msg)

    @property
    def errors(self):
        return [i for i in self.items if i["level"] == "error"]

    @property
    def warnings(self):
        return [i for i in self.items if i["level"] == "warn"]

    @property
    def infos(self):
        return [i for i in self.items if i["level"] == "info"]


def load_yaml(path: pathlib.Path, rep: Report):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:  # 壊れた YAML はそれ自体がエラー
        rep.err("Y1", str(path), f"YAML を読めない: {str(e).splitlines()[0]}")
        return {}


def items_of(doc) -> list[dict]:
    if isinstance(doc, dict):
        return [i for i in (doc.get("items") or []) if isinstance(i, dict)]
    return []


def walk(obj, key=None):
    """(キー, 値) を再帰でたどる。値は文字列だけ返す。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, key)
    elif isinstance(obj, str):
        yield key, obj


def id_lines(path: pathlib.Path) -> dict[tuple[str, str], set[int]]:
    """（一番上の欄の名前（items など）, id）→ その id の行の番号（1 から）。API の定義（paths）は x-id を見る。
    ファイルを 1 回だけ読んで全部の id の表を作る（id ごとに読み直すと、重なりが多いときに何分も掛かる）。"""
    def pairs(node):
        return [(k.value, v) for k, v in node.value] if isinstance(node, yaml.MappingNode) else []

    out: dict[tuple[str, str], set[int]] = {}
    for key, v in pairs(yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.SafeLoader)):
        name, rows = "id", v.value if isinstance(v, yaml.SequenceNode) else []
        if key == "paths":
            name, rows = "x-id", [op for _, ops in pairs(v) for _, op in pairs(ops)]
        for row in rows:
            for k, x in pairs(row):
                if k == name and isinstance(x, yaml.ScalarNode):
                    out.setdefault((key, x.value), set()).add(x.start_mark.line + 1)
    return out


def as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def empty(v) -> bool:
    return v is None or v == "" or v == [] or (isinstance(v, str) and v.strip().upper() == "TBD")


class Repo:
    def __init__(self, root: pathlib.Path, rep: Report):
        self.root = root
        self.rep = rep
        proj = load_yaml(root / "project.yaml", rep) if (root / "project.yaml").exists() else {}
        self.project = proj.get("project", {}) if isinstance(proj, dict) else {}
        self.checks = proj.get("checks", {}) if isinstance(proj, dict) else {}
        self.biz = self.project.get("business", "main")
        self.req: dict[str, dict] = {}
        self.design: dict[str, dict] = {}
        self.entities: dict[str, dict] = {}
        self.rules: dict[str, dict] = {}
        self.screens: dict[str, dict] = {}
        self.openapi: dict = {}
        self.units: list[tuple[str, dict]] = []
        self.features: list[pathlib.Path] = []
        sd = root / "specs/design" / self.biz
        if (root / CATALOG).exists():
            load_yaml(root / CATALOG, rep)   # 読めないときは構文エラーとして出す
        self.catalog, _ = render_forms.load_catalog(root)   # 案件の様式（docs/templates/templates.yaml）を重ねる
        if not (root / CATALOG).exists() and not self.catalog.get("documents"):
            self.catalog = {}
        self.path: dict[tuple[str, str], str] = {}   # (req|design, ファイル名) → 相対パス
        self.req = self._load(REQ_DIR, "req")
        self.design = self._load(DESIGN_DIR, "design")
        self.ops = self._load(OPS_DIR, "ops")
        self.decisions = load_yaml(root / DECISIONS, rep) if (root / DECISIONS).exists() else {}
        for p in sorted((sd / "entities").glob("*.yaml")):
            d = load_yaml(p, rep)
            if d.get("id"):
                self.entities[d["id"]] = d | {"_file": str(p.relative_to(root))}
        for p in sorted((sd / "rules").glob("*.yaml")):
            d = load_yaml(p, rep)
            if d.get("id"):
                self.rules[d["id"]] = d | {"_file": str(p.relative_to(root))}
        for p in sorted((sd / "screens").glob("*.yaml")):
            d = load_yaml(p, rep)
            if d.get("id"):
                self.screens[d["id"]] = d | {"_file": str(p.relative_to(root))}
        if (sd / "openapi.yaml").exists():
            self.openapi = load_yaml(sd / "openapi.yaml", rep)
        for p in sorted((root / "specs/unit").rglob("*.yaml")):
            for it in items_of(load_yaml(p, rep)):
                self.units.append((str(p.relative_to(root)), it))
        self.features = sorted((root / "specs/features").rglob("*.feature"))

        # ID の登録簿（定義する場所は 1 つ。functions.yaml と詳細の画面は既存の ID を広げるだけ）
        self.ids: dict[str, str] = {}
        self.rows: dict[tuple[str, str], list[str]] = {}   # （ID, ファイル）→ その ID の行がある欄（重なりを見る）
        self.deleted: dict[str, str] = {}   # 削除にした行（status: 削除。ID は使い回さないので行は残す）の ID → 置き換え先（replaced_by）
        defs = [(self.rp(n), d, False) for n, d in self.req.items()]
        defs += [(self.dp(n), d, n in EXTENDS) for n, d in self.design.items()]
        defs += [(DECISIONS, self.decisions, False)] if self.decisions else []
        for where, doc, extends in defs:
            rows = [("items", i) for i in items_of(doc)]
            rows += [("processes", i) for i in doc.get("processes", []) if isinstance(i, dict)] if isinstance(doc, dict) else []
            for key, it in rows:
                if extends and it.get("id") in self.ids:
                    self.rows.setdefault((it["id"], where), []).append(key)   # 要件の行を広げる（定義ではない）。ファイルの中の重なりは見る
                    continue
                self.define(it.get("id"), where, key)
                if it.get("id") and str(it.get("status") or "").strip() == "削除":
                    rb = it.get("replaced_by")
                    self.deleted[str(it["id"])] = "・".join(map(str, rb)) if isinstance(rb, list) else str(rb or "").strip()
        dmw = self.rp("data-model.yaml") if "data-model.yaml" in self.req else ""
        for a in (self.req.get("data-model.yaml") or {}).get("areas") or [] if dmw else []:   # データモデル（概念）の主題領域（DA-NN）
            if isinstance(a, dict):
                self.define(a.get("id"), dmw, "areas")
        aw = self.dp("architecture.yaml") if "architecture.yaml" in self.design else ""
        for x in (self.design.get("architecture.yaml") or {}).get("data_protection") or [] if aw else []:   # 異常とデータの保護（DP-NN）
            if isinstance(x, dict):
                self.define(x.get("id"), aw, "data_protection")
        for x in (self.req.get("traceability.yaml") or {}).get("new") or []:   # 追跡表の現行に無い新規の行（TL-NN。items の行は上で登録）
            if isinstance(x, dict):
                self.define(x.get("id"), self.rp("traceability.yaml"), "new")
        for eid, e in self.entities.items():
            self.define(eid, e["_file"])
        for rid, r in self.rules.items():
            self.define(rid, r["_file"])
        for api_id, _op in self.api_ops():
            self.define(api_id, str((sd / "openapi.yaml").relative_to(root)), "paths")
        for where, ut in self.units:
            self.define(ut.get("id"), where)
        at: dict[str, dict[tuple[str, str], set[int]]] = {}   # 重なりのあるファイル → id の行番号の表
        for (i, where), keys in self.rows.items():
            if len(keys) > 1:
                if where not in at:
                    at[where] = id_lines(root / where)
                lines = "・".join(map(str, sorted(set().union(*[at[where].get((k, str(i)), set()) for k in keys]))))
                rep.err("Y2", where, f"{i} が同じファイルの中に {len(keys)} 回ある{f'（{lines} 行目）' if lines else ''}。同じ物なら 1 つにまとめ、"
                                     "別の物なら 1 つを残してほかを使っていない番号に付け直す（確定したテストの名前にある番号は変えない）。"
                                     "付け直したら、その番号を指している所（ほかの原本・feature のタグ）も直す")
        # 要件の段の想定の画面（functional-requirements.yaml の screens）。指してよい ID。定義の場所は設計の画面一覧なので ids に入れない
        screens = self.req.get("functional-requirements.yaml", {}).get("screens")
        self.assumed_screens = {str(x["id"]) for x in screens or [] if isinstance(x, dict) and x.get("id")}

    def _load(self, base: str, area: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for p in sorted((self.root / base).rglob("*.yaml")):
            rel = str(p.relative_to(self.root))
            if CANDIDATES in rel:
                continue   # 採番前の問合せの候補（tools/inquiries.py merge が取り込む）
            if rel == common_scan.CANDIDATES:
                continue   # 共通の候補の採否（社内向けの作業の記録で、文書の原本でない。check_common が読む）
            if p.name in out:
                self.rep.err("Y2", rel, f"同じ名前のファイルが 2 つある（{self.path[(area, p.name)]}）")
                continue
            out[p.name] = load_yaml(p, self.rep)
            self.path[(area, p.name)] = rel
        return out

    def expected_dir(self, base: str, name: str) -> str | None:
        for sub, names in ((self.catalog.get("layout") or {}).get(base) or {}).items():
            if name in (names or []):
                return base if sub == "." else f"{base}/{sub}"
        return None

    def rp(self, name: str) -> str:
        """要件のファイルの相対パス（無ければ目録の置き場所）。"""
        return self.path.get(("req", name)) or f"{self.expected_dir(REQ_DIR, name) or REQ_DIR}/{name}"

    def dp(self, name: str) -> str:
        return self.path.get(("design", name)) or f"{self.expected_dir(DESIGN_DIR, name) or DESIGN_DIR}/{name}"

    def define(self, i, where, key="items"):
        if not i:
            return
        if i in self.ids and self.ids[i] != where:
            self.rep.err("Y2", where, f"{i} が 2 か所で定義されている（{self.ids[i]}）")
        self.ids[i] = where
        self.rows.setdefault((i, where), []).append(key)

    def api_ops(self):
        for path, ops in (self.openapi.get("paths") or {}).items():
            for method, op in (ops or {}).items():
                if isinstance(op, dict) and op.get("x-id"):
                    yield op["x-id"], op | {"_path": f"{method.upper()} {path}"}

    def exists(self, i: str) -> bool:
        return i in self.ids or i in ALWAYS_EXISTS or i in self.assumed_screens

    def r(self, name):
        return self.req.get(name, {})

    def d(self, name):
        return self.design.get(name, {})


# ---------------------------------------------------------------- Y5 流れの書き方で切れた値
FLOW_GLOBS = ("project.yaml", "docs/**/*.yaml", "docs/**/*.yml", "specs/**/*.yaml", "specs/**/*.yml")
PAIRS = (("（", "）"), ("(", ")"), ("「", "」"), ("『", "』"), ("【", "】"))
NUMBER_RE = re.compile(r"[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?")
THOUSANDS_HEAD_RE = re.compile(r"(?<![A-Za-z\d.])\d{1,3}$")   # 桁区切りの前の 1〜3 桁（v1・A1 は番号なので数えない）


class Cut(NamedTuple):
    line: int
    key: str
    head: str     # 切れた後に残った値
    value: str    # 元の値の全体（引用符で包むべき文）
    start: int    # 元の値の始まりと終わり（文字の位置）
    end: int
    events: tuple[int, int]   # 元の値が割れてできた、YAML の出来事の番号の範囲
    manual: str   # 機械で直せない理由。直せるなら空


def quoted(value: str) -> str:
    """一重引用符で包んだ YAML の書き方（一重引用符の中は \\ を解かない。' だけ '' にする）。"""
    return "'" + value.replace("'", "''") + "'"


def yaml_events(text: str):
    return yaml.parse(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))   # libyaml があれば 10 倍速い


def _flow_collections(text: str):
    """流れの書き方（{…}・[…]）の (並びか, 直下の要素) を返す。引用符の無い値は plain。"""
    stack: list[dict] = []
    for n, ev in enumerate(yaml_events(text)):
        if isinstance(ev, yaml.CollectionStartEvent):
            node = {"flow": bool(ev.flow_style), "seq": isinstance(ev, yaml.SequenceStartEvent), "kids": [], "n": n,
                    "start": ev.start_mark, "value": None, "plain": False, "scalar": False}
            if stack:
                stack[-1]["kids"].append(node)
            stack.append(node)
        elif isinstance(ev, yaml.CollectionEndEvent):
            node = stack.pop()
            node["end"] = ev.end_mark
            if node["flow"]:
                yield node["seq"], node["kids"]
        elif isinstance(ev, yaml.NodeEvent) and stack:
            stack[-1]["kids"].append({"value": getattr(ev, "value", None), "start": ev.start_mark, "end": ev.end_mark, "n": n,
                                      "plain": isinstance(ev, yaml.ScalarEvent) and not ev.style,   # libyaml の plain は style が空文字
                                      "scalar": isinstance(ev, yaml.ScalarEvent)})


def _empty(node: dict) -> bool:
    """書かれていない値（「:」の無いキーの値・「k:」の後）。"""
    return node["plain"] and node["value"] == ""


def _cut_here(text: str, seq: bool, kids: list, i: int, head: int | None) -> bool:
    """kids[i] が、直前の引用符の無い値をカンマで切った残りか。head は切れた値の始まり（続きを見ているとき）。"""
    a, b = kids[i - 1], kids[i]
    gap = text[a["end"].index:b["start"].index]
    if "," not in gap or not b["plain"]:
        return False
    if not seq and i % 2:   # キーと値の間はカンマで区切られない
        return False
    if head is None and _empty(a):   # 値の無いキーの並び（{a, b}）は、値が切れたのではない
        return False
    # 1 「:」の無いキー（値の無い項目）が出来た
    if not seq and _empty(kids[i + 1]) and ":" not in text[b["end"].index:kids[i + 1]["start"].index]:
        return True
    if not a["plain"]:
        return False
    # 2 桁区切り（1,000）。数の並び（[0.01,999.99]・[001,002]・[1,200]）は拾わない
    if (gap == "," and THOUSANDS_HEAD_RE.search(a["value"]) and re.match(r"\d{3}(?!\d)", b["value"])
            and (not b["value"].isdigit() or b["value"].startswith("0"))
            and not (NUMBER_RE.fullmatch(a["value"]) and NUMBER_RE.fullmatch(b["value"]))):
        return True
    # 3 開いた括弧がカンマの後で閉じる（2 つ以上のカンマをまたいでも、閉じる所まで）
    before = text[kids[i - 1 if head is None else head]["start"].index:a["end"].index]
    for o, c in PAIRS:
        if before.count(o) > before.count(c) and any(k["plain"] and k["value"].count(c) > k["value"].count(o)
                                                     for k in kids[i:]):
            return True
    # 4 「。」を含む長い文がキーになった
    return not seq and "。" in b["value"]


def flow_cuts(text: str) -> list[Cut]:
    """流れの書き方で、引用符の無い値がカンマで切れた所。読めない YAML は空（Y1）。"""
    if "{" not in text and "[" not in text:
        return []
    out = []
    try:
        for seq, kids in _flow_collections(text):
            step = 1 if seq else 2
            head = last = None   # 切れた値の始まりの位置と、残りの終わりの位置（カンマが 2 つ以上でも 1 件にする）
            for i in range(step, len(kids), step):
                if _cut_here(text, seq, kids, i, head):
                    if head is None:
                        head = i - 1
                    last = i if seq else i + 1
                elif head is not None:
                    out.append(_cut(text, seq, kids, head, last))
                    head = None
            if head is not None:
                out.append(_cut(text, seq, kids, head, last))
    except yaml.YAMLError:
        return []
    return sorted(out)


def _cut(text: str, seq: bool, kids: list, head: int, last: int) -> Cut:
    a = kids[head]
    key = "" if seq or not head % 2 else str(kids[head - 1]["value"] or "")
    end = kids[last - 1 if _empty(kids[last]) else last]["end"].index   # 空の値の位置は次の区切りを指す
    span = text[a["start"].index:end]
    value = re.sub(r"[ \t]*\r?\n[ \t]*", " ", span)   # 行をまたぐ値は、YAML の読み方どおり空白 1 つにつなぐ
    parts = kids[head:last + 1]
    if not all(k["scalar"] and k["plain"] for k in parts):
        manual = "引用符の付いた値や入れ子が混じる"
    elif re.search(r"(^|\s)#", span):
        manual = "途中にコメントがある"
    elif span.startswith(("&", "!")):
        manual = "アンカーかタグが付いている"
    elif re.search(r"\n[ \t]*\r?\n", span):
        manual = "途中に空行がある"
    else:
        manual = ""
    return Cut(a["start"].line + 1, key, str(a["value"] or ""), value, a["start"].index, end,
               (a["n"], kids[last]["n"]), manual)


def check_flow_cuts(repo: "Repo", rep: Report):
    """Y5（エラー）: 原本の YAML の流れの書き方で、引用符の無い値がカンマで切れている。"""
    for p in sorted({p for g in FLOW_GLOBS for p in repo.root.glob(g)}):
        for c in flow_cuts(p.read_text(encoding="utf-8-sig", errors="replace")):
            name = f"{c.key} の値" if c.key else "値"
            fixed = f"{c.key}: {quoted(c.value)}" if c.key else quoted(c.value)
            how = (f"{c.manual}ので、手で直す" if c.manual else
                   f"値の全体を引用符で包む（{fixed}）。tools/quote_cuts.py でまとめて直せる")
            rep.err("Y5", p.relative_to(repo.root).as_posix(),
                    f"{c.line} 行: 引用符の無い値がカンマで切れている。{name}が「{c.head}」で切れ、残りは別の項目になっている。{how}")


def check_bool_keys(repo: "Repo", rep: Report):
    """Y7（警告）: 原本のキーが引用符の無い true・false。0.8 までの道具は yes・no・on・off のキーを真偽値に読み、書き戻すと true・false にした。
    元の字は決められない（no か off か）ので、行と見込みを知らせるだけで書き戻さない。"""
    for p in sorted({p for g in FLOW_GLOBS for p in repo.root.glob(g)}):
        try:
            hits = yaml.bool_keys(p.read_text(encoding="utf-8-sig", errors="replace"))
        except yaml.YAMLError:   # Y1 が受け持つ
            continue
        for line, key in hits:
            yes = key.lower() == "true"
            was = "yes か on" if yes else "no か off"
            twin = "" if yes else "。番号の no に直すときは、取り込みが足した同じ番号の空の行があれば消す"   # 残すと道具は後ろの空の行を読む
            rep.warn("Y7", p.relative_to(repo.root).as_posix(),
                     f"{line} 行: キーが {key} になっている。前の版の道具が {was} のキーを書き換えて保存した見込み。"
                     f"元のキーに直す（ほんとうに {key} というキーなら引用符で包む）{twin}")


# ---------------------------------------------------------------- 検査
def _without_reasons(doc):
    """作り方の定義の absent（書かない欄 → 無くてよい理由）を除いた物。欄の名前が参照の項目（screens など）と同じでも、値は理由の文である。"""
    parts = doc.get("components") if isinstance(doc, dict) else None
    if not isinstance(parts, list):
        return doc
    return {**doc, "components": [{k: v for k, v in c.items() if k != "absent"} if isinstance(c, dict) else c for c in parts]}


def check_refs(repo: Repo, rep: Report):
    """どの文書でも、外部キーの ID が実在するか。"""
    sources = [(repo.rp(n), d) for n, d in repo.req.items()]
    sources += [(repo.dp(n), d) for n, d in repo.design.items()]
    sources += [(repo.path[("ops", n)], d) for n, d in repo.ops.items()]
    sources += [(DECISIONS, repo.decisions)] if repo.decisions else []
    sources += [(e["_file"], e) for e in list(repo.entities.values()) + list(repo.rules.values()) + list(repo.screens.values())]
    sources += [(w, u) for w, u in repo.units]
    for where, doc in sources:
        for key, val in walk(_without_reasons(doc) if where.endswith("/build-definition.yaml") else doc):
            if key not in REF_KEYS:
                continue
            for i in ID_RE.findall(val):
                if not repo.exists(i):
                    rep.err("Y3", where, f"{key} の {i} が見つからない")
            if id_shapes.malformed(val, key in ID_ONLY_KEYS):
                rep.warn("Y6", where, f"{key} の「{val.strip()[:40]}」は ID の形でない（接頭-番号。例 SC-01）。参照として読まないので実在を確かめない")
    check_deleted_refs(repo, rep)


# 削除にした行を指していてよい項目（履歴・置き換えの跡）
# blocks は問合せ・未決の側の逆向きのつながり（tools/inquiries.py link がそろえる。回答の後は跡になる）
HISTORY_KEYS = {"replaced_by", "supersedes", "affects", "decided_by", "reflected_to", "inquiry", "question", "basis", "source", "context",
                "blocks"}


def check_deleted_refs(repo: Repo, rep: Report):
    """Y4（警告）: 生きている行が、削除にした行（status: 削除）を指している（例: アーキテクチャの fn が削除した機能要件を指す）。
    決定の記録と、履歴・置き換えの跡の項目（HISTORY_KEYS）は見ない。"""
    if not repo.deleted:
        return
    sources = [(repo.rp(n), d) for n, d in repo.req.items()] + [(repo.dp(n), d) for n, d in repo.design.items()]
    for where, doc in sources:
        rows = items_of(doc) + ([i for i in doc.get("screens", []) if isinstance(i, dict)] if isinstance(doc, dict) else [])
        for row in rows:
            if str(row.get("status") or "").strip() == "削除":
                continue
            seen = set()
            for key, val in walk(row):
                if key not in REF_KEYS or key in HISTORY_KEYS:
                    continue
                for i in ID_RE.findall(val):
                    if i in repo.deleted and i != row.get("id") and (key, i) not in seen:
                        seen.add((key, i))
                        to = repo.deleted[i]
                        rep.warn("Y4", where, f"{row.get('id') or '行'} の {key} が、削除にした {i} を指している"
                                              + (f"（置き換え先は {to}。指す先を直すか、外す）" if to else "（指す先を直すか、外す）"))


def check_requirements(repo: Repo, rep: Report):
    # R1 RFP の全項目に行き先がある
    for it in items_of(repo.r("rfp-items.yaml")):
        route = it.get("route") or {}
        if not as_list(route.get("to")) and not route.get("out_of_scope"):
            rep.err("R1", repo.rp("rfp-items.yaml"), f"{it.get('id')} に行き先（要望・問合せ・対象外と理由）が無い")
    # R2 要件にした要望は、どれかの業務要件につながる
    brs = items_of(repo.r("business-requirements.yaml"))
    linked_rq = {i for br in brs for i in as_list(br.get("requests"))}
    for it in items_of(repo.r("requests.yaml")):
        if it.get("handling") == "要件にした" and it.get("id") not in linked_rq and brs:
            rep.err("R2", repo.rp("requests.yaml"), f"{it['id']} は「要件にした」が、どの業務要件にもつながっていない")
        if it.get("handling") in ("対象外", "未決") and empty(it.get("reason")):
            rep.warn("R2", repo.rp("requests.yaml"), f"{it.get('id')} は{it.get('handling')}だが理由が無い")
    # R3 業務要件 → 誰の業務か
    sh = {i.get("id") for i in items_of(repo.r("stakeholders.yaml"))}
    for br in brs:
        roles = as_list(br.get("target_roles"))
        if not roles:
            rep.err("R3", repo.rp("business-requirements.yaml"), f"{br.get('id')} に改善の対象（target_roles）が無い")
        for r in roles:
            if r not in sh:
                rep.err("R3", repo.rp("business-requirements.yaml"), f"{br.get('id')} の対象 {r} がステークホルダー一覧に無い")
    # R4 業務要件 → システム要件 / R5 システム要件 → 業務要件
    fns = items_of(repo.r("functional-requirements.yaml"))
    nfs = items_of(repo.r("nonfunctional-requirements.yaml"))
    sys_refs = {b for x in fns + nfs for b in as_list(x.get("br"))}
    if fns or nfs:
        for br in brs:
            by_sys = any(isinstance(s, dict) and s.get("by") == "システム" for s in as_list(br.get("system_scope")))
            if by_sys and br.get("id") not in sys_refs:
                rep.err("R4", repo.rp("business-requirements.yaml"), f"{br.get('id')} はシステムでやる業務があるが、どの機能要件・非機能要件にもつながっていない")
    for x in fns:
        if not as_list(x.get("br")):
            rep.err("R5", repo.rp("functional-requirements.yaml"), f"{x.get('id')} に根拠の業務要件（br）が無い")
    for x in nfs:
        if not as_list(x.get("br")):
            rep.err("R5", repo.rp("nonfunctional-requirements.yaml"), f"{x.get('id')} に根拠（業務要件・BR-000・RFP）が無い")


def check_inquiry_candidates(repo: Repo, rep: Report):
    need = ["inputs", "outputs", "rules", "volume", "roles", "exceptions"]
    for x in items_of(repo.r("functional-requirements.yaml")):
        if x.get("kind", "機能") != "機能":
            continue
        miss = [k for k in need if empty(x.get(k))]
        if miss and not x.get("inquiry"):
            rep.warn("A1", repo.rp("functional-requirements.yaml"), f"{x.get('id')} に設計に要る項目が無い: {', '.join(miss)}（問合せの候補）")
    for x in items_of(repo.r("nonfunctional-requirements.yaml")):
        miss = [k for k in ("target", "measure") if empty(x.get(k))]
        if miss and not x.get("inquiry"):
            rep.warn("A1", repo.rp("nonfunctional-requirements.yaml"), f"{x.get('id')} に目標値か測り方が無い（問合せの候補）")
    words = repo.checks.get("ambiguous_words") or []
    for name, doc in repo.req.items():
        if name in SKIP_TEXT_FILES:
            continue
        for key, val in walk(doc):
            if key in TEXT_KEYS:
                bare = QUOTE_RE.sub("", val)   # 「」で囲んだ写しは対象外
                for word in words:
                    if word in bare:
                        rep.warn("A2", repo.rp(name), f"曖昧な言葉「{word}」: {val[:40]}（問合せの候補）")


def term_index(repo: Repo):
    g = items_of(repo.r("glossary.yaml"))
    bad: dict[str, str] = {}
    for t in g:
        for alt in as_list(t.get("avoid")) + as_list(t.get("customer_terms")):
            if alt:
                bad[alt] = t.get("term", "")
    return g, bad


def check_terms(repo: Repo, rep: Report, release: str | None):
    g, bad = term_index(repo)
    if not g:
        return
    terms_all = sorted({t.get("term") for t in g if t.get("term")}, key=len, reverse=True)
    level = repo.checks.get("glossary", "warn")
    add = rep.err if level == "error" else rep.warn
    texts: list[tuple[str, str, str]] = []
    for name, doc in repo.req.items():
        if name not in SKIP_TEXT_FILES:
            texts += [(repo.rp(name), k, v) for k, v in walk(doc)]
    for name, doc in repo.design.items():
        texts += [(repo.dp(name), k, v) for k, v in walk(doc)]
    for e in list(repo.entities.values()) + list(repo.rules.values()):
        texts += [(e["_file"], k, v) for k, v in walk(e)]
    for f in repo.features:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.strip().startswith(("#", "@")):
                texts.append((str(f.relative_to(repo.root)), "gherkin", line))
    for where, key, val in texts:
        if key not in TEXT_KEYS and key != "gherkin":
            continue
        bare = QUOTE_RE.sub("", val)
        for alt, term in bad.items():
            if term in bare:
                continue
            text = bare
            for longer in terms_all:
                if alt in longer and longer != alt:
                    text = text.replace(longer, "")   # 避ける語を含む別の用語（例: 取引先コード）は外す
            hit = re.search(rf"(?<![A-Za-z0-9]){re.escape(alt)}(?![A-Za-z0-9])", text) if alt.isascii() else (alt in text)
            if hit:
                add("T1", where, f"「{alt}」は用語集で「{term}」に寄せる言い方: {val.strip()[:40]}")
    # T2 候補のままの用語を使っている（要件のタグを止める）
    cand = {t.get("id") for t in g if t.get("status") != "確定"}
    used = set()
    for name, doc in repo.req.items():
        for key, val in walk(doc):
            if key == "terms":
                used |= set(ID_RE.findall(val))
    hits = sorted(used & cand)
    if release == "req":
        for tid in hits:
            rep.warn("T2", repo.rp("glossary.yaml"), f"{tid} は候補のまま要件で使われている（確定は人）")
    elif hits:
        more = "…" if len(hits) > 8 else ""
        rep.warn("T2", repo.rp("glossary.yaml"), f"候補のまま要件で使われている用語が {len(hits)} 件（{', '.join(hits[:8])}{more}）。要件のタグの前に人が確定する")
    # T3 用語の「対応するもの」とエンティティ名
    if repo.entities:
        names = {e.get("name") for e in repo.entities.values()}
        names |= {n[:-3] for n in names if isinstance(n, str) and n.endswith("ヘッダ")}   # 用語は業務の呼び名（受注ヘッダ → 受注）
        for t in g:
            ent = (t.get("maps_to") or {}).get("entity")
            if ent and ent not in names:
                add("T3", repo.rp("glossary.yaml"), f"{t.get('id')} の対応するエンティティ「{ent}」が設計に無い")


def check_data_model(repo: Repo, rep: Report, release: str | None):
    """DM1〜DM3 データモデル（概念）。判定は tools/data_model.py の checks（文書と同じ読み方）。"""
    import data_model as DMX
    if "data-model.yaml" not in repo.req and release != "req":
        return
    where = repo.rp("data-model.yaml") if "data-model.yaml" in repo.req else "docs/01-requirements/03-system/data-model.yaml"
    data = {k[:-5]: v for k, v in repo.req.items() if k in ("data-model.yaml", "business-requirements.yaml", "functional-requirements.yaml")}
    for level, code, msg in DMX.checks(data, release):
        (rep.err if level == "error" else rep.warn)(code, where, msg)


def check_release_req(repo: Repo, rep: Report):
    for it in items_of(repo.r("inquiries.yaml")):
        if it.get("stage") == "要件" and naming.sumi(it.get("status")) not in DONE_INQ:
            rep.err("R6", repo.rp("inquiries.yaml"), f"{it.get('id')}（止まるもの: 要件）が未回答（{it.get('status')}）。回答か仮置きにするまで要件のタグを打たない")
    for need in ("requests.yaml", "business-requirements.yaml", "functional-requirements.yaml", "nonfunctional-requirements.yaml", "stakeholders.yaml"):
        if need not in repo.req:
            rep.err("R7", "docs/01-requirements/", f"{need} が無い")


def check_release_spec_inquiries(repo: Repo, rep: Report):
    for it in items_of(repo.r("inquiries.yaml")):
        if it.get("stage") == "設計" and naming.sumi(it.get("status")) not in DONE_INQ:
            rep.err("R6", repo.rp("inquiries.yaml"), f"{it.get('id')}（止まるもの: 設計）が未回答（{it.get('status')}）。回答か仮置きにするまで設計のタグを打たない")


def inquiry_links(repo: Repo):
    """問合せ・未決（INQ・Q）と、それを指す行の対応。tools/inquiries.py link も使う。

    返すもの:
      rows:    行の ID → (ファイル, その行が inquiry・question で指す INQ・Q の集合)
      targets: INQ・Q の ID → (ファイル, blocks の集合)
    """
    rows: dict[str, tuple[str, set]] = {}
    targets: dict[str, tuple[str, set]] = {}
    docs = [(repo.rp(n), n, d) for n, d in repo.req.items()] + [(repo.dp(n), n, d) for n, d in repo.design.items()]
    for where, name, doc in docs:
        own = name in ("inquiries.yaml", "scope.yaml")   # この 2 つの question は問いの本文
        for it in items_of(doc) + ([i for i in doc.get("processes", []) if isinstance(i, dict)] if isinstance(doc, dict) else []):
            iid = it.get("id")
            if not iid:
                continue
            if own and re.match(rf"{id_shapes.of('INQ', 'Q')}$", str(iid)):
                targets[iid] = (where, set(ID_RE.findall(" ".join(map(str, as_list(it.get("blocks")))))))
            refs = set()
            for key, val in walk({k: v for k, v in it.items() if not (own and k == "question")}):
                if key in ("inquiry", "question"):
                    refs |= {x for x in ID_RE.findall(val) if re.match(rf"{id_shapes.of('INQ', 'Q')}$", x)}
            if refs and iid not in rows:
                rows[iid] = (where, refs)
            elif refs:
                rows[iid] = (rows[iid][0], rows[iid][1] | refs)
    return rows, targets


def check_backrefs(repo: Repo, rep: Report):
    """B1 問合せ・未決の blocks と、行の inquiry・question が両方向でそろっているか。"""
    rows, targets = inquiry_links(repo)
    for tid, (where, blocks) in targets.items():
        for b in sorted(blocks):
            if b in repo.ids and tid not in rows.get(b, ("", set()))[1]:
                rep.warn("B1", where, f"{tid} の blocks に {b} があるが、{b} の inquiry・question が {tid} を指していない（tools/inquiries.py link でそろう）")
    for rid, (where, refs) in rows.items():
        for t in sorted(refs):
            if t in targets and rid not in targets[t][1]:
                rep.warn("B1", where, f"{rid} が {t} を指しているが、{t} の blocks に {rid} が無い（tools/inquiries.py link でそろう）")


def inquiry_summary_gaps(rows: list) -> list[str]:
    """概要（summary）の無い問合せの ID。社内のみの行と削除の行は、客先の本に出ないので見ない。"""
    import inquiries as INQ
    return [str(r.get("id")) for r in rows or [] if isinstance(r, dict) and r.get("id") and str(r.get("status") or "") != "削除"
            and not INQ.is_internal(r) and empty(r.get("summary"))]


def check_inquiry_summaries(repo: Repo, rep: Report):
    """B2 概要の無い問合せ。出典の「どこで決まったか」の表（tools/origins.py）に「概要なし」と出る。要件がある案件だけ見る。"""
    if not repo.r("functional-requirements.yaml"):
        return
    gaps = inquiry_summary_gaps(items_of(repo.r("inquiries.yaml")))
    if gaps:
        more = f" ほか {len(gaps) - 5} 件" if len(gaps) > 5 else ""
        rep.warn("B2", repo.rp("inquiries.yaml"), f"概要（summary）の無い問合せが {len(gaps)} 件（{'・'.join(gaps[:5])}{more}）。出典の「どこで決まったか」に"
                                                  "「概要なし」と出る。決まった中身（答えの無い物は何を聞いているか）を 1 文で書く")


def check_design(repo: Repo, rep: Report):
    fn_d = items_of(repo.d("functions.yaml"))
    if not (fn_d or repo.entities):
        return
    req_fn = {x.get("id"): x for x in items_of(repo.r("functional-requirements.yaml"))}
    seen = set()
    for f in fn_d:
        seen.add(f.get("id"))
        if f.get("id") not in req_fn:
            rep.err("D1", repo.dp("functions.yaml"), f"{f.get('id')} が機能要件に無い（機能 ID は要件から引き継ぐ）")
        if not (as_list(f.get("screens")) or as_list(f.get("apis")) or as_list(f.get("batches"))):
            rep.err("D1", repo.dp("functions.yaml"), f"{f.get('id')} に画面・API・バッチのどれもつながっていない")
    for i, x in req_fn.items():
        if x.get("kind", "機能") in ("機能", "画面") and i not in seen and fn_d:
            rep.warn("D1", repo.dp("functions.yaml"), f"機能要件 {i} が機能一覧に無い")
    # D2 CRUD
    names = {e.get("name"): e for e in repo.entities.values()}
    creators = set()
    for c in items_of(repo.d("crud.yaml")):
        if c.get("entity") not in names:
            rep.err("D2", repo.dp("crud.yaml"), f"{c.get('fn')} が使うエンティティ「{c.get('entity')}」が無い")
        if "C" in str(c.get("ops", "")):
            creators.add(c.get("entity"))
    if repo.d("crud.yaml"):
        for n in names:
            if n not in creators:
                rep.warn("D2", repo.dp("crud.yaml"), f"エンティティ「{n}」を作る（C）機能が無い")
    # D3 画面・IF の項目の行き先
    def attr_ok(ref: str) -> bool:
        if "." not in ref:
            return False
        en, at = ref.split(".", 1)
        e = names.get(en)
        return bool(e) and any(a.get("name") == at for a in e.get("attributes", []))
    for sid, s in repo.screens.items():
        if sid not in repo.ids:
            rep.err("D3", s["_file"], f"{sid} が画面一覧に無い")
        for fld in s.get("fields", []):
            if fld.get("maps_to") and not attr_ok(fld["maps_to"]):
                rep.warn("D3", s["_file"], f"項目「{fld.get('name')}」の行き先 {fld['maps_to']} がエンティティの属性に無い")
    for itf in items_of(repo.d("interfaces.yaml")):
        for fld in itf.get("fields", []):
            if fld.get("to") and not attr_ok(fld["to"]):
                rep.warn("D3", repo.dp("interfaces.yaml"), f"{itf.get('id')} の項目「{fld.get('name')}」の行き先 {fld['to']} が無い")


def check_screen_details(repo: Repo, rep: Report):
    """D4 画面詳細設計書の中身: 項目・動き（ボタン・イベント）・メッセージ。動きの行き先とメッセージの参照は実在すること。"""
    listed = {s.get("id"): s for s in items_of(repo.d("screens.yaml"))}
    if not listed:
        return
    for sid in listed:
        det = repo.screens.get(sid)
        if det is None:
            rep.warn("D4", repo.dp("screens.yaml"), f"{sid} に画面の詳細（項目・動き・メッセージ）が無い（画面詳細設計書が一覧の行だけになる）")
            continue
        where = det["_file"]
        if not det.get("fields"):
            rep.warn("D4", where, f"{sid} に項目（fields）が無い")
        for f in det.get("fields") or []:
            if isinstance(f, dict) and not f.get("type"):
                rep.warn("D4", where, f"{sid} の項目「{f.get('name')}」に型が無い")
        if not det.get("events"):
            rep.warn("D4", where, f"{sid} に動き（events: ボタン・イベント → 処理・行き先）が無い")
        msgs = common_scan.message_ids(det)   # 共通メッセージを ref で指す行も含む
        for e in det.get("events") or []:
            if not isinstance(e, dict):
                continue
            if e.get("next") and e["next"] not in listed:
                rep.err("D4", where, f"{sid} の動き「{e.get('trigger')}」の行き先 {e['next']} が画面一覧に無い")
            if e.get("message") and e["message"] not in msgs:
                rep.err("D4", where, f"{sid} の動き「{e.get('trigger')}」のメッセージ {e['message']} が messages に無い")


def check_common(repo: Repo, rep: Report, build: bool = False):
    """UI1〜UI15 画面の型と共通部品・共通の候補の採否（tools/common_scan.py）。build は実装の検査（UI11 の置き場の有無）。"""
    path = repo.root / common_scan.CANDIDATES
    recorded = load_yaml(path, rep) if path.is_file() else None
    found = common_scan.check(repo.screens, repo.d("ui-parts.yaml"), repo.openapi, list(repo.entities.values()), recorded)
    found += common_scan.code_check(repo.root, repo.d("ui-parts.yaml"), build)
    for level, code, where, msg in found:
        (rep.err if level == "error" else rep.warn)(code, where or repo.dp(common_scan.STEM + ".yaml"), msg)


AGREEMENT_KEYS = ("file", "version", "owner", "check")   # interfaces.yaml の agreement に書ける欄


def near_agreement(key: str) -> bool:
    """欄の名前が agreement の打ち間違いか（大文字と小文字の違い、または 2 字までの抜け・余り・書き違い・隣の入れ替え）。
    名前の形から推し量るので、知らせるだけに使う。"""
    want, got = "agreement", key.lower()
    if key == want or abs(len(got) - len(want)) > 2:
        return False
    rows = [list(range(len(want) + 1))]
    for i, c in enumerate(got, 1):
        row = [i]
        for j, w in enumerate(want, 1):
            cost = min(rows[-1][j] + 1, row[j - 1] + 1, rows[-1][j - 1] + (c != w))
            if i > 1 and j > 1 and c == want[j - 2] and got[i - 2] == w:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1] <= 2


def check_interface_details(repo: Repo, rep: Report):
    """D5 IF 詳細設計書の中身: 項目の対応・エラーの扱い・再送。相手の担当と合意する表なので、欠けは警告で出す。
    入出力の項目（fields）は必須（オーナー指摘 2026-12-21「IF 情報足りなくね？」）。"""
    people_ids = {str(p.get("id")) for p in items_of(repo.r("stakeholders.yaml")) if str(p.get("status") or "") != "削除"}
    for itf in items_of(repo.d("interfaces.yaml")):
        iid = itf.get("id")
        if not itf.get("fields"):
            rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} に入出力の項目の対応（fields）が無い（相手の項目・型・桁・必須・こちらの項目）")
        for f in itf.get("fields") or []:
            if isinstance(f, dict) and not (f.get("to") or f.get("from")):
                rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} の項目「{f.get('name')}」にこちらの項目（to / from）が無い")
            if isinstance(f, dict) and not f.get("type"):
                rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} の項目「{f.get('name')}」に型・桁（type）が無い")
        if not itf.get("errors"):
            rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} にエラーの扱い（errors）が無い")
        if not itf.get("retry"):
            rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} に再送の決め（retry: 回数・間隔・止めた後）が無い")
        for k in itf:
            if near_agreement(str(k)):
                rep.warn("D5.打ち間違い", repo.dp("interfaces.yaml"), f"{iid} の欄「{k}」は agreement（取り決めのファイル）の打ち間違いに見える。"
                                                              "このままでは設計書に「取り決めのファイル」「設計書との照合」の 2 行が出ない")
        if "agreement" in itf:
            a = itf["agreement"]
            file = str(a.get("file") or "").strip() if isinstance(a, dict) else ""
            unknown = sorted(str(k) for k in a if k not in AGREEMENT_KEYS) if isinstance(a, dict) else []
            if unknown:
                rep.err("D5", repo.dp("interfaces.yaml"), f"{iid} の agreement に知らない欄がある: {'・'.join(unknown)}（書けるのは {'・'.join(AGREEMENT_KEYS)}）")
            owners = as_list(a.get("owner")) if isinstance(a, dict) else []
            gone = [str(x) for x in owners if str(x).startswith("SH-") and str(x) not in people_ids]
            if gone:
                rep.err("D5", repo.dp("interfaces.yaml"), f"{iid} の agreement の owner {'・'.join(gone)} が関係者（stakeholders.yaml）に無い")
            if not file:
                rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} の agreement（取り決めのファイル）に file（リポジトリの直下からの場所）が無い")
            elif pathlib.PurePosixPath(file).is_absolute() or not (repo.root / file).is_file():
                rep.warn("D5", repo.dp("interfaces.yaml"), f"{iid} の取り決めのファイル {file} が無い（場所はリポジトリの直下から書く）")


PROGRAM_KINDS = {"screen", "app", "api", "batch", "queue"}   # 方式の図の kind のうち、プログラムを置く構成要素（DB・認証・外のサービスは除く）


def check_design_components(repo: Repo, rep: Report):
    """D26 任意の欄の書き忘れと食い違い: モジュールの container（モジュール設計書の「構成要素」の列）と、
    architecture.yaml の http_api（API 一覧の「HTTP のほかの方式」の 1 文）。"""
    arch = repo.d("architecture.yaml")
    if not isinstance(arch, dict) or not arch:
        return
    rows = [c for c in arch.get("containers") or [] if isinstance(c, dict)]
    known = {str(c[k]) for c in rows for k in ("name", "label") if c.get(k)}
    mods = [m for m in items_of(repo.d("modules.yaml")) if str(m.get("status") or "") != "削除"]
    where = repo.dp("modules.yaml")

    def named(list_: list) -> str:
        hits = [f"{m.get('label') or m.get('name')}（{m.get('id')}）" for m in list_]
        return "・".join(hits[:8]) + (f" ほか {len(hits) - 8} 件" if len(hits) > 8 else "")

    written = [m for m in mods if as_list(m.get("container"))]
    missing = [m for m in mods if not as_list(m.get("container"))]
    for m in written:
        for v in as_list(m.get("container")):
            if str(v) not in known:
                rep.warn("D26", where, f"{m.get('id')} の container「{v}」が方式設計書の構成要素（architecture.yaml の containers）に無い")
    if written and missing:
        rep.err("D26", where, f"container があるモジュールと無いモジュールが混じっている。無いのは {named(missing)}")
    elif missing:
        diagram = arch.get("diagram") if isinstance(arch.get("diagram"), dict) else {}
        places = [c for layer in diagram.get("layers") or [] if isinstance(layer, dict)
                  for c in layer.get("components") or [] if isinstance(c, dict) and c.get("kind") in PROGRAM_KINDS]
        if len(places) > 1:
            rep.warn("D26.未記入", where, f"プログラムを置く構成要素が {len(places)} あるのに、container の無いモジュールがある: {named(missing)}"
                                       "（書くと、モジュール設計書に「構成要素」の列が出る）")

    at = repo.dp("architecture.yaml")
    flag, ops = arch.get("http_api"), [str(i) for i, _ in repo.api_ops()]
    if flag is not None and not isinstance(flag, bool):
        rep.warn("D26", at, f"http_api は true か false で書く（今は「{flag}」）")
    elif flag is False and ops:
        rep.warn("D26", at, f"http_api が false なのに、API の定義に操作がある（{'・'.join(ops[:5])}）")
    elif flag is False and not items_of(repo.d("interfaces.yaml")):
        rep.warn("D26", at, "http_api が false なのに外部 IF が無い。API の一覧と項目は外部 IF（interfaces.yaml）に書く")
    elif flag is not False and not ops:
        rep.warn("D26.未記入", at, "API の定義に操作が 1 つも無い。HTTP の API が無いシステムなら http_api: false を書く"
                                 "（API 一覧が「該当なし」になる。取り決めのファイルがあるつなぎがあれば、示し先の 1 文も出る）")


def check_integration_tests(repo: Repo, rep: Report):
    """D6 結合テスト: シナリオにパターン、パターンに期待値。外部 IF はどれかのシナリオでまたぐこと。"""
    tests = items_of(repo.d("integration-tests.yaml"))
    where = repo.dp("integration-tests.yaml")
    if not tests:
        if items_of(repo.d("functions.yaml")):
            rep.warn("D6", where, "結合テストのシナリオが無い（基本設計で機能・画面・IF をまたぐシナリオを決める）")
        return
    covered = set()
    for t in tests:
        pats = [p for p in t.get("patterns") or [] if isinstance(p, dict)]
        if not pats:
            rep.err("D6", where, f"{t.get('id')} にパターンが無い")
        for p in pats:
            if empty(p.get("expected")):
                rep.err("D6", where, f"{t.get('id')} のパターン「{p.get('name') or p.get('id')}」に期待値が無い")
            if empty(p.get("steps")):
                rep.warn("D6", where, f"{t.get('id')} のパターン「{p.get('name') or p.get('id')}」に手順が無い")
        if len(as_list(t.get("fn"))) < 2 and not as_list(t.get("interfaces")) and not as_list(t.get("migration")):   # 移行ツールのつなぎは 1 機能でも結合
            rep.warn("D6", where, f"{t.get('id')} が機能を 1 つしかまたがない（1 機能だけなら単体テスト）")
        covered |= set(as_list(t.get("interfaces")))
    for itf in items_of(repo.d("interfaces.yaml")):
        if itf.get("id") not in covered:
            rep.warn("D6", where, f"外部 IF {itf.get('id')}（{itf.get('name')}）をまたぐ結合テストのシナリオが無い")


def check_function_details(repo: Repo, rep: Report):
    """D7 機能詳細設計書・バッチ詳細設計書の中身: 入力・処理・出力（バッチは失敗の扱いと再実行）。"""
    for f in items_of(repo.d("functions.yaml")):
        lack = [n for k, n in (("input", "入力"), ("process", "処理"), ("output", "出力")) if empty(f.get(k))]
        if lack:
            rep.warn("D7", repo.dp("functions.yaml"), f"{f.get('id')} に{'・'.join(lack)}が無い（機能詳細設計書のシートが空になる）")
    for b in items_of(repo.d("batches.yaml")):
        lack = [n for k, n in (("process", "処理の手順"), ("errors", "失敗の扱い"), ("rerun", "再実行の仕方")) if empty(b.get(k))]
        if lack:
            rep.warn("D7", repo.dp("batches.yaml"), f"{b.get('id')} に{'・'.join(lack)}が無い")


def check_function_anchor(repo: Repo, rep: Report, release: str | None):
    """FA1〜FA3 機能要件（誰が・いつ・何のためにと守る原則。tools/function_anchor.py）。範囲を書いていない案件では何も出ない。"""
    if repo.project.get("anchor_businesses") if isinstance(repo.project, dict) else None:
        import function_anchor
        for level, code, where, msg in function_anchor.check(repo, release):
            getattr(rep, "err" if level == "error" else "warn")(code, where, msg)


def check_changes(repo: Repo, rep: Report, release: str | None, gate_name: str | None = None):
    """CH1〜CH14 追加開発（変更の要求）。台帳（tools/change_log.py）と変更のファイル（tools/change_file.py）。どちらも無い案件では何も出ない。"""
    import change_record
    if not change_record.in_use(repo.root):
        return
    import change_file
    import change_log
    for level, code, msg in change_file.ledger_levels(repo.root, change_log.check_items(repo.root), release):
        rep.add(level, code, change_log.FILE, msg)
    for level, code, where, msg in change_file.check(repo.root, release, gate_name):
        rep.add(level, code, where, msg)


def check_business_groups(repo: Repo, rep: Report):
    """D8 業務ごとの基本設計書の分け方（tools/design_books.py の Model.businesses と同じ判定）: 機能と画面は要件の業務に入れる。
    ログイン・メニューの画面ではないのに共通に落ちたもの（機能要件に業務要件が無い・画面に業務が無い）を警告で出す。
    行に business（業務の名前）を書くか、機能要件の br・画面の bp をつなげば業務に入る。"""
    if not items_of(repo.d("functions.yaml")) or not repo.catalog:
        return
    import design_books as DB
    m = DB.Model(repo.root, repo.catalog, repo.project)
    common = next((g for g in m.businesses() if g["id"] == DB.COMMON), None)
    if not common or not m.bp:
        return
    hub = {s for s in common["screens"] if any(h in m.name(s) for h in ("ログイン", "メニュー")) or
           DB._screen_type(m, next((x for x in m.items("screens") if str(x.get("id")) == s), {})) in DB.HUB_TYPES}
    for kind, stem, label in (("functions", "functions.yaml", "機能"), ("screens", "screens.yaml", "画面")):
        for rid in common[kind]:
            if rid in hub:
                continue
            x = next((y for y in m.items(kind) if str(y.get("id")) == rid), {})
            if str(x.get("business") or "") == DB.COMMON:
                continue   # 共通と書いた行
            rep.warn("D8", repo.dp(stem), f"{label} {rid}（{m.name(rid)}）がどの業務にも入らず、共通の基本設計書に入る"
                     "（機能要件に業務要件をつなぐか、画面に業務を書くか、行に business で業務の名前を書く）")


def check_operations(repo: Repo, rep: Report):
    """SF2・SF3 基本設計のシステム化業務フロー: 手順ごとの画面の操作・起動と、書くテーブルの欠けと食い違い（tools/system_flow.py）。"""
    if not items_of(repo.d("functions.yaml")):
        return
    import design_books as DB
    import diagrams as DG
    import system_flow as SF
    m = DB.Model(repo.root, repo.catalog, repo.project)
    data = {k: m.y.get("req:" + k) for k in ("business-requirements", "stakeholders", "functional-requirements", "data-model")}
    data.update({k: m.y.get(k) for k in ("system-flows", "functions", "screens", "batches", "interfaces", "crud")})
    if not (data["business-requirements"] or {}).get("processes"):
        return
    DG.set_people(data)
    for code, msg in SF.operation_problems(data, m.entities, m.screen_details):
        rep.warn(code, repo.dp("system-flows.yaml"), f"システム化業務フロー: {msg}")


def check_func_design(repo: Repo, rep: Report, release: str | None):
    """D16〜D18 異常とデータの保護・画面の入出力・機能仕様とバックエンドの処理（tools/func_design.py。文書と同じ読み方）。"""
    if not items_of(repo.d("functions.yaml")):
        return
    import design_books as DB
    import func_design as FD
    m = DB.Model(repo.root, repo.catalog, repo.project)
    root = repo.root / "templates/checklists"
    for level, code, where, msg in FD.checks(m, release, protection_path=(root / "data-protection.yaml") if (root / "data-protection.yaml").exists() else None,
                                              screens_path=(root / "common-screens.yaml") if (root / "common-screens.yaml").exists() else None,
                                              standard_path=(repo.root / "templates/standards/data.yaml") if (repo.root / "templates/standards/data.yaml").exists() else None):
        (rep.err if level == "error" else rep.warn)(code, where, msg)


def parse_features(repo: Repo, rep: Report):
    """シナリオごとのタグを返す。gherkin-official があれば構文も検査する。"""
    out = []
    try:
        from gherkin.parser import Parser
        from gherkin.token_scanner import TokenScanner
    except ImportError:
        Parser = None
    for f in repo.features:
        rel = str(f.relative_to(repo.root))
        text = f.read_text(encoding="utf-8")
        if not text.lstrip().startswith("# language: ja"):
            rep.err("G1", rel, "先頭に `# language: ja` が無い")
        if Parser:
            try:
                doc = Parser().parse(TokenScanner(text))
            except Exception as e:  # 構文エラー
                rep.err("G1", rel, "Gherkin の構文: " + " / ".join(l.strip() for l in str(e).splitlines() if l.strip())[:300])
                continue
            feat = doc.get("feature") or {}
            ftags = [t["name"] for t in feat.get("tags", [])]
            for ch in feat.get("children", []):
                blocks = [ch["rule"]] if "rule" in ch else [ch]
                for b in blocks:
                    sc = b.get("scenario")
                    kids = b.get("children", []) if "rule" in ch else []
                    scs = [sc] if sc else [k["scenario"] for k in kids if "scenario" in k]
                    for s in scs:
                        tags = ftags + [t["name"] for t in s.get("tags", [])]
                        whens = [st for st in s.get("steps", []) if st.get("keywordType") == "Action"]
                        out.append((rel, s.get("name", ""), tags, len(whens)))
        else:
            ftags, pend = [], []
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("@"):
                    pend += s.split()
                elif s.startswith("機能"):
                    ftags, pend = pend, []
                elif s.startswith(("シナリオ", "シナリオアウトライン")):
                    out.append((rel, s, ftags + pend, 1))
                    pend = []
    return out


def check_design_trace(repo: Repo, rep: Report, release: str | None):
    """D19〜D21 要件からアプリの設計への落とし込み・落とし込みの粗さ・機能ごとの実装できるかの点検（tools/design_trace.py）。"""
    import design_trace
    for level, code, where, msg in design_trace.check(repo, release):
        rep.add(level, code, where, msg)


def check_design_conflicts(repo: Repo, rep: Report, release: str | None):
    """D22 同じ機能を受け持つ機能・バッチ・結合テストの食い違いと、段の排他と方式の DP の食い違い（tools/design_conflicts.py）。"""
    import design_conflicts
    for level, code, where, msg in design_conflicts.check(repo, release):
        (rep.err if level == "error" else rep.warn)(code, where, msg)


def check_gherkin(repo: Repo, rep: Report, release: str | None):
    if not repo.features:
        if release == "spec":
            rep.err("G3", "specs/features/", "シナリオが 1 本も無い")
        return
    scs = parse_features(repo, rep)
    tagged = set()
    for rel, name, tags, whens in scs:
        ids = [t[1:] for t in tags if ID_RE.fullmatch(t[1:])]
        for i in ids:
            if not repo.exists(i):
                rep.err("G2", rel, f"シナリオ「{name}」のタグ @{i} が要件・設計に無い")
        tagged |= set(ids)
        if not any(i.startswith(("RQ-", "FN-", "NF-")) for i in ids):
            rep.err("G2", rel, f"シナリオ「{name}」に要件 ID のタグが無い")
        if whens > 1:
            rep.warn("G4", rel, f"シナリオ「{name}」の「もし」が {whens} つある（1 シナリオ 1 振る舞い）")
        if "@wip" in tags and release == "spec":
            rep.err("G5", rel, f"シナリオ「{name}」が @wip のまま")
    for x in items_of(repo.r("functional-requirements.yaml")) + items_of(repo.r("nonfunctional-requirements.yaml")):
        if x.get("id") not in tagged:
            rep.warn("G3", "specs/features/", f"{x.get('id')} に受け入れのシナリオが無い")


def required_patterns(repo: Repo) -> dict[str, int]:
    """詳細の YAML から、単体テスト仕様に要るパターン（出どころ → 要る数）を数える。"""
    need: dict[str, int] = {}
    for rid, r in repo.rules.items():
        for rule in r.get("rules", []):
            need[f"{rid}#{rule.get('id')}"] = 1
    for eid, e in repo.entities.items():
        st = e.get("states") or {}
        states = set()
        for t in st.get("transitions", []):
            need[f"{eid}#{t.get('from')}->{t.get('to')}"] = 1
            states |= {t.get("from"), t.get("to")}
        for s in sorted(x for x in states if x):
            need[f"{eid}#{s}->禁止"] = 1
    for api_id, op in repo.api_ops():
        for code in op.get("x-error-codes", []) or []:
            need[f"{api_id}#{code}"] = 1
    for sid, s in repo.screens.items():
        for fld in s.get("fields", []):
            if "min" in fld or "max" in fld:
                need[f"{sid}#{fld.get('name')}"] = 2  # しきい値の両側
    return need


def shared_part_ids(repo: Repo) -> set[str]:
    """画面の型・共通部品・共通メッセージの ID（ui-parts.yaml）。単体テストの出どころに書ける。"""
    doc = repo.d("ui-parts.yaml") or {}
    return {str(x["id"]) for key in ("patterns", "parts", "messages") for x in doc.get(key) or [] if isinstance(x, dict) and x.get("id")}


def own_screens(root: pathlib.Path) -> list[str]:
    """作り方の定義で、案件が自分で書いた画面の部品（共有の部品の置き場所を持つ物）。使えない定義は stack.py check が言う。"""
    import own_definition
    from stacks import definition
    try:
        g = own_definition.own(root)
    except definition.DefinitionError:
        return []
    return [c.id for c in g.d.components if "bundle" not in c.data and (c.data.get("screens") or {}).get("shared")] if g else []


def _some(ids: list[str], limit: int = 10) -> str:
    return "・".join(ids[:limit]) + (f" ほか（全部で {len(ids)} 件）" if len(ids) > limit else "")


def check_unit_titles(repo: Repo, rep: Report) -> tuple[bool, str]:
    """U7 ケースの題（tools/unit_title.py）。checks.unit_case_title が error の案件は原本ごとに誤りにする（止めない案件は
    直す件数を 1 行にまとめて返す）。返すのは (止める案件か, 知らせる文)。"""
    mode = str(repo.checks.get(unit_title.KEY, "warn"))
    if mode not in ("error", "warn"):
        rep.err("U7", "project.yaml", f"checks.{unit_title.KEY} は error か warn を書く（今は {mode}）")
    strict = mode != "warn"          # 書き間違いは、止める側に倒す
    names = {str(m.get("id")): str(m.get("name") or "") for m in items_of(repo.d("modules.yaml"))}
    module = lambda ut: names.get(str((ut.get("target") if isinstance(ut.get("target"), dict) else {}).get("module")), "")  # noqa: E731
    found: dict[tuple[str, str], list[str]] = {}
    mixed: list[str] = []
    for where, ut in repo.units:
        for kind in unit_title.faults(ut, module(ut)):
            found.setdefault((kind, where), []).append(str(ut.get("id")))
        if not unit_title.faults(ut, module(ut)) and unit_title.mentions(ut, module(ut)):
            mixed.append(str(ut.get("id")))
    same = unit_title.duplicates(repo.units)
    if mixed and strict:
        rep.add("info", "U7", "specs/unit/", f"題に番号やエラーの記号・部品の名前が混ざるケースが {len(mixed)} 件（{_some(mixed, 5)}）。題は業務の言葉で書く")
    if strict:
        for (kind, where), ids in sorted(found.items(), key=lambda x: (x[0][1], x[0][0])):
            said = "が無い" if kind == unit_title.MISSING else f"が{unit_title.SAYS[kind]}"
            rep.err("U7", where, f"ケースの題（name）{said}: {_some(ids)}（書き方は .claude/skills/test-plan の「ケースの題」）")
        for rows in same:
            rep.err("U7", rows[0][0], f"同じ冊でケースの題（name）が重なる: {_some([str(u.get('id')) for _, u in rows])}「{rows[0][1]['name']}」")
    note = ""
    # project.yaml の無い場所（部品だけの確かめ）には、切り替えの欄が無いので知らせない
    if not strict and (found or same) and (repo.root / "project.yaml").is_file():
        count = {kind: sum(len(v) for (k, _), v in found.items() if k == kind) for kind in unit_title.SAYS}
        count[unit_title.SAME] = sum(len(rows) for rows in same)
        parts = "・".join(f"{unit_title.SAYS[k]} {n} 件" for k, n in count.items() if n)
        note = (f"単体テスト仕様のケースの題（name）に直す所がある: {parts}。書き終えたら project.yaml の checks に "
                f"{unit_title.KEY}: error を足すと、検査が止める")
    return strict, note


def check_unit_spec(repo: Repo, rep: Report, release: str | None = None):
    need = required_patterns(repo)
    if not need and not repo.units:
        return
    shared = shared_part_ids(repo)
    have: dict[str, int] = {}
    untitled: list[tuple[str, str]] = []
    strict, note = check_unit_titles(repo, rep)
    for where, ut in repo.units:
        src = ut.get("from", "")
        have[src] = have.get(src, 0) + 1
        if src and src.split("#")[0] not in repo.ids and src.split("#")[0] not in shared:
            rep.err("U2", where, f"{ut.get('id')} の出どころ {src} が設計に無い")
        if empty(ut.get("expected")):
            rep.err("U2", where, f"{ut.get('id')} に期待値が無い")
        if empty(ut.get("name")) and empty(ut.get("from")):
            untitled.append((where, str(ut.get("id"))))
    if untitled and not strict:      # 止める案件は、題が無いことを check_unit_titles が誤りにする
        # 止めない案件は、版のタグを打つ検査（--release）では知らせるだけにする（中の警告はここで誤りに変わる）
        (rep.warn if not release else lambda *a: rep.add("info", *a))("U7", "specs/unit/", f"題（name）も出どころ（from）も無いケースが {len(untitled)} 件（{len({w for w, _ in untitled})} 本の原本）。"
                                      f"{'・'.join(i for _, i in untitled[:5])}{' ほか' if len(untitled) > 5 else ''}。"
                                      "単体テスト仕様書の「ケース」の欄が「—」になる。name に何を確かめるかを 1 行で書く"
                                      + (f"（{note}）" if note else ""))   # かっこの中は、ゲートの記録と比べる鍵に入らない
    elif note:
        rep.add("info", "U7", "specs/unit/", note)
    for src, n in sorted(need.items()):
        if have.get(src, 0) < n:
            (rep.err if repo.units else rep.warn)(
                "U1", "specs/unit/", f"{src} の単体テストのパターンが足りない（要る {n} / ある {have.get(src, 0)}）")
    if repo.units and shared and (own := own_screens(repo.root)) and not any(src.split("#")[0] in shared for src in have):
        rep.warn("U1", "specs/unit/", f"部品 {'・'.join(own)} の共有の部品の単体テストが 1 件も無い（出どころに PA-NN か MSG-CNN を書く。"
                                      "番号の無い試験は確定できないので、共通部品の周が止まる）")


def check_test_trace(repo: Repo, rep: Report, release: str | None):
    """TC1〜TC6 テストの側の点検（tools/test_trace.py。オーナー指摘 2026-12-21「テストも同様だよ！」）。
    要件と設計の部品を確かめるテストの段・異常系と境界値の抜け・テストケースが実行できる書き方か。"""
    import test_trace
    for level, code, where, msg in test_trace.check(repo, release):
        rep.add(level, code, where, msg)


def check_level_cover(repo: Repo, rep: Report, release: str | None):
    """LV1〜LV4 テストの段（内部結合・外部結合・総合）ごとのシナリオの網羅と段のタグ（tools/level_cover.py）。"""
    import level_cover
    import partner_mock
    for level, code, where, msg in level_cover.check(repo, release):
        rep.add(level, code, where, msg)
    for where, msg in partner_mock.drift(repo):   # 作った模擬は確定の指紋から外れるので、原本から作り直した物と照らす
        rep.err("LV2", where, msg)


def check_unit_tests(repo: Repo, rep: Report):
    """U3 テストの名前の UT 番号（どのテストも）と、テストの無い UT（凍結して確定した feature の分だけ。unit_test_scope）。"""
    tdir = repo.root / "tests/unit"
    spec_ids = {ut.get("id") for _, ut in repo.units}
    found: set[str] = set()
    for p in tdir.rglob("test_*.py"):
        if "internal" in p.parts:
            continue
        for m in re.finditer(r"def (test_\w+)", p.read_text(encoding="utf-8")):
            ids = {f"UT-{n}" for n in re.findall(id_shapes.TEST_NAME_UT, m.group(1), flags=re.I)}
            if not ids:
                rep.err("U3", str(p.relative_to(repo.root)), f"{m.group(1)} に UT 番号が無い（仕様の外のテストは tests/unit/internal/ に置く）")
            for i in ids - spec_ids:
                rep.err("U3", str(p.relative_to(repo.root)), f"{m.group(1)} の {i} が単体テスト仕様に無い")
            found |= ids
    import test_lock
    if g := test_lock.own(repo.root):          # 作り方の定義のある案件は、定義の契約の試験からも読む
        from stacks import stack
        names = stack.units(repo.root, g.d)[2]
        for f in g.files():
            if g.kind(f) != "test" or f.startswith("tests/unit/"):
                continue
            for n, _ in sorted(g.units(f, (repo.root / f).read_text(encoding="utf-8", errors="replace"))):
                if n not in names:
                    rep.err("U3", f, f"UT-{n:03} が単体テスト仕様に無い")
                found.add(names.get(n, f"UT-{n:03}"))
    if not repo.units:
        return
    for i, why in sorted(unit_test_scope(repo, rep, found).items()):
        if i not in found:
            rep.err("U3", "tests/unit/", f"{i} （{why}）のテストが無い")


def unit_owners(repo: Repo, features: list[str]) -> dict[str, tuple[set[str], str]]:
    """UT の ID → (受け持つ feature, その理由)。実装は feature ごとの周なので、UT はそれを作る feature に求める。
    1. 機能を選ぶ: fn の列の先頭（無ければ出どころからたどった機能の全部）。ただし、作るモジュール（target.module）の機能
       （modules.yaml の fn）に先頭が無く、fn の列の後ろにあれば、そちら（受注のデータを移行の道具で入れる UT は、移行が作る）
    2. feature を選ぶ: その @FN を一番多く付けている feature。タグを付けた feature の全部にすると、ほかの feature の筋書きが
       1 回触れただけの機能の分まで 1 周で求めることになる
    3. 同じ数なら、その中で、作るモジュールの機能の @FN を一番多く付けている feature。絞れなければ全部（どの周でも求める）
    どこかで手がかりが無ければ、手前の決め方に戻す。feature の無い UT は、全部の feature が対象になったときに求める。"""
    import freeze_scope
    tags: dict[str, dict[str, int]] = {}                           # 機能 → {feature: @FN を付けた回数}
    for name, f in zip(features, repo.features):
        for block in freeze_scope._tag_blocks(f):
            for t in block:
                if t.startswith("FN-"):
                    tags.setdefault(t, {})
                    tags[t][name] = tags[t].get(name, 0) + 1

    def most(fns: list[str]) -> set[str]:
        total: dict[str, int] = {}
        for fn in fns:
            for name, k in tags.get(fn, {}).items():
                total[name] = total.get(name, 0) + k
        return {n for n, k in total.items() if k == max(total.values())}

    made = {str(m.get("id")): [str(x) for x in as_list(m.get("fn"))] for m in items_of(repo.d("modules.yaml"))}
    derived = freeze_scope.functions_by_id(repo) if any(not ut.get("fn") for _, ut in repo.units) else {}
    out: dict[str, tuple[set[str], str]] = {}
    for _where, ut in repo.units:
        uid = str(ut.get("id"))
        written = [str(x) for x in as_list(ut.get("fn")) if str(x).startswith("FN-")]
        fns = written[:1] or sorted(derived.get(uid, set()))
        target = ut.get("target")
        module = str(target.get("module")) if isinstance(target, dict) else ""
        makes = made.get(module, [])
        later = [fn for fn in written[1:] if fn in makes and fn in tags]
        by = ""
        if later and written[0] not in makes:
            fns, by = later[:1], f"{module} が作る "
        owners: set[str] = set()
        why = []
        for fn in fns:
            top = most([fn])
            note = f"{by}{fn} の @ が一番多い"
            if len(top) > 1:
                top = top & most(makes) or top
                note = f"{by}{fn} の @ は同じ数で、" + (f"{module} の機能の @ が一番多い" if len(top) == 1 else "作るモジュールからも 1 つに絞れない")
            if top:
                owners |= top
                why.append(note)
        before = out.get(uid, (set(), ""))   # 番号の重なり（Y2）を直すまでの間も、どの行の受け持ちも落とさない
        out[uid] = (before[0] | owners, "・".join(dict.fromkeys([x for x in [before[1], *why] if x])))
    return out


def unit_test_scope(repo: Repo, rep: Report, found: set[str]) -> dict[str, str]:
    """テストが要る UT の ID → 受け持ちの feature とその理由: 最新の凍結の版の本文の features に入っていて、確定の一覧
    （test_lock.py）がある feature の UT。まだ周の来ていない feature の分は求めない。受け持ちは unit_owners で決める。
    feature ごとの UT の数と抜けの数（found に無い数）を情報の行に出す。"""
    import freeze_scope
    import test_lock
    base = repo.root / freeze_scope.FEATURES_DIR
    features = [p.relative_to(base).with_suffix("").as_posix() for p in repo.features]
    locks = test_lock.load(repo.root)[0]
    tag = test_lock.latest_spec(repo.root)
    if not tag:
        if locks:
            rep.warn("U3", test_lock.LOCKS, "確定の一覧はあるが、凍結の版のタグ spec/v* が手元に無いので、単体テストの抜けを見ていない"
                                            "（浅い checkout なら git fetch --tags）")
        return {}
    body = test_lock.git(repo.root, "tag", "-l", "--format=%(contents)", tag).stdout
    line = re.search(r"^features: (.*)$", body, re.M)
    names = line[1].split() if line else ["all"]   # features の行の無い版は、部分の凍結より前の形（全部の凍結）
    if names == ["all"]:
        frozen = set(features)
    else:
        frozen = set()
        for n in names:
            try:
                frozen |= {pathlib.PurePosixPath(f).relative_to(freeze_scope.FEATURES_DIR).with_suffix("").as_posix()
                           for f in freeze_scope._feature_files(repo.root, [n])}
            except ValueError:
                pass   # 凍結の後で消えた feature
    # 一覧の名前は feature の名前（sales/order）・フォルダ（sales）・重ならないファイル名（order）
    stems = [f.rsplit("/", 1)[-1] for f in features]
    locked: set[str] = set()
    for lock in sorted(locks):
        key = lock.removesuffix(".feature")
        hit = set()
        for f in features:
            parts = f.split("/")
            called = ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
            called += [parts[-1]] if stems.count(parts[-1]) == 1 else []
            if any(test_lock.path_of(repo.root, n).stem == key for n in called):
                hit.add(f)
        if not hit:
            rep.warn("U3", f"{test_lock.LOCKS}/{lock}.json",
                     f"確定の一覧 {lock} が {freeze_scope.FEATURES_DIR} のどれにも当たらない（その分の単体テストの抜けは見ていない）")
        locked |= hit
    target = frozen & locked
    owners = unit_owners(repo, features)
    whole = target == set(features)
    need = {i: f"{'・'.join(sorted(o))} の受け持ち。{why}" if o else "受け持ちの feature は無いが、全部の feature が確定した"
            for i, (o, why) in owners.items() if o & target or (whole and not o)}
    groups = [(f, [i for i in need if f in owners[i][0]]) for f in sorted(target)]
    groups.append(("受け持ちなし", [i for i in need if not owners[i][0]]))
    counts = " / ".join(f"{name}: UT {len(ids)} 件・抜け {len(set(ids) - found)} 件" for name, ids in groups if ids)
    rest = sorted(i for i, (o, _) in owners.items() if not o and i not in need)
    rep.add("info", "U3", "tests/unit/",
            f"単体テストの抜け {len(set(need) - found)} 件" + (f"（{counts}）" if counts else "")
            + f"。見るのは、凍結して確定した feature {len(target)} 本の UT {len(need)} 件（単体テスト仕様は全部で {len(repo.units)} 件）"
            + (f"。受け持ちなしの {len(rest)} 件（{', '.join(rest[:3])}{' ほか' if len(rest) > 3 else ''}）は、全部の feature が確定したときに求める"
               if rest else ""))
    return need


def check_contract_tests(repo: Repo, rep: Report):
    """U4 契約のテストの飛ばし・除外・収集の失敗・失敗（tools/contract_tests.py）/ U5 確定の一覧との食い違い /
    U6 確定していない契約のテスト（tools/test_lock.py。一覧が 1 つも無い案件は警告）。"""
    import contract_tests
    import test_lock
    for where, msg in test_lock.problems(repo.root):
        rep.err("U5", where, msg)
    rest = test_lock.unlisted(repo.root)
    if rest:
        old = "。前の形の印 .claude/state/tests-locked は使わない" if (repo.root / ".claude/state/tests-locked").exists() else ""
        report = rep.err if test_lock.load(repo.root)[0] else rep.warn      # 一覧を使い始めた案件は、漏れを通さない
        report("U6", "tests/", f"確定の一覧に無い契約のテストが {len(rest)} 件（{', '.join(rest[:3])}{' ほか' if len(rest) > 3 else ''}）。"
                                 f"期待値が決まったら test_lock.py lock --feature <名前>{old}")
    bad = contract_tests.run(repo.root)
    if g := test_lock.own(repo.root):
        mine = [c.id for c in g.d.components if "bundle" not in c.data and c.globs["test"]]
        if mine:
            rep.add("info", "U4", "tests/", f"部品 {'・'.join(mine)} の試験は、ここでは走らせない（結果の照らしは、CI の parts の組と終わりの守りがする。"
                                            "手元では uv run python tools/stacks/parts.py test --all）")
    for where, msg in bad[:20]:
        rep.err("U4", where, msg)
    if len(bad) > 20:
        rep.err("U4", "tests/", f"ほか {len(bad) - 20} 件")


def doc_files(repo: Repo):
    """原本の YAML（領域・ファイル名・相対パス・中身）。"""
    for n, d in repo.req.items():
        yield "req", n, repo.rp(n), d
    for n, d in repo.design.items():
        yield "design", n, repo.dp(n), d
    for n, d in repo.ops.items():
        yield "ops", n, repo.path[("ops", n)], d
    if repo.decisions:
        yield "project", "decisions.yaml", DECISIONS, repo.decisions


def check_meta(repo: Repo, rep: Report):
    """M1 meta が無い / M2 renders_to が空・目録に無い文書や章 / M3 置き場所が目録と違う。"""
    files = list(doc_files(repo))
    if not files:
        return
    if not repo.catalog:
        rep.warn("M2", CATALOG, "文書の目録が無い（meta.renders_to を確かめられない）")
        return
    docs = {d.get("id"): {str(p.get("part")) for p in d.get("parts") or []} for d in repo.catalog.get("documents") or []}
    alias = {str(o): d.get("id") for d in repo.catalog.get("documents") or [] for o in d.get("formerly") or []}
    bases = {"req": REQ_DIR, "design": DESIGN_DIR, "project": "docs/00-project", "ops": OPS_DIR}
    for area, name, rel, doc in files:
        exp = repo.expected_dir(bases[area], name)
        if exp is None:
            rep.warn("M3", rel, f"{name} は目録（{CATALOG}）の layout に無いファイル")
        elif str(pathlib.PurePosixPath(rel).parent) != exp:
            rep.warn("M3", rel, f"置き場所が目録と違う（{exp}/ に置く）")
        if name in NOT_RENDERED:
            continue
        meta = doc.get("meta") if isinstance(doc, dict) else None
        if not isinstance(meta, dict):
            rep.warn("M1", rel, "meta（どの文書の元か）が無い")
            continue
        targets = as_list(meta.get("renders_to"))
        if not targets:
            rep.warn("M2", rel, "meta.renders_to が空")
        for t in targets:
            if isinstance(t, dict) and t.get("doc") in alias:
                rep.warn("M4", rel, f"前の成果物 ID {t['doc']} を指している（{alias[t['doc']]} に書き換える）")
                t = {**t, "doc": alias[t["doc"]]}
            if not isinstance(t, dict) or t.get("doc") not in docs:
                rep.warn("M2", rel, f"目録に無い文書を指している: {t}")
            elif str(t.get("part")) not in docs[t["doc"]]:
                rep.warn("M2", rel, f"{t['doc']} に章 {t.get('part')} が無い")


def check_decisions(repo: Repo, rep: Report):
    """C1 回答済の問合せに決定が無い / C2 決定の記録の必須項目。参照の実在は Y3 が見る。"""
    for it in items_of(repo.r("inquiries.yaml")):
        if naming.sumi(it.get("status")) in ("回答済", "反映済"):
            dcs = [i for v in as_list(it.get("reflected_to")) for i in ID_RE.findall(str(v)) if i.startswith("DC-")]
            if not dcs:
                rep.warn("C1", repo.rp("inquiries.yaml"), f"{it.get('id')} は{it.get('status')}だが、reflected_to に決定の記録（DC）が無い")
    for d in items_of(repo.decisions):
        miss = [k for k in ("decision", "decided_on", "decided_by") if empty(d.get(k))]
        if miss:
            rep.err("C2", DECISIONS, f"{d.get('id')} に {', '.join(miss)} が無い")
        if not as_list(d.get("affects")):
            rep.warn("C2", DECISIONS, f"{d.get('id')} に影響を受ける ID（affects）が無い")


DOC_ID_RE = re.compile(r"DOC-[XPRDTBIO]\d{2}(-(DS|IPA|C\d+))?")


def check_doc_ids(repo: Repo, rep: Report):
    """N1 成果物 ID の形 / N2 重複。前の ID（formerly）が今の ID とぶつかるのも重複として見る。
    重ね合わせる前の各ファイルで見る（templates.yaml が documents.yaml と同じ ID を書くのは上書きで、重複ではない）。"""
    for rel in (CATALOG, "docs/templates/templates.yaml"):
        p = repo.root / rel
        try:
            raw = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
        except yaml.YAMLError:
            continue
        ids = [str(d.get("id")) for d in (raw or {}).get("documents") or [] if isinstance(d, dict)]
        for x in sorted({i for i in ids if ids.count(i) > 1}):
            rep.err("N2", rel, f"成果物 ID {x} が {ids.count(x)} 回ある（ID は使い回さない。廃止した文書は status: 廃止 で残す）")
    seen: dict[str, str] = {}
    for d in (repo.catalog or {}).get("documents") or []:
        did = str(d.get("id", ""))
        if not DOC_ID_RE.fullmatch(did):
            rep.err("N1", CATALOG, f"成果物 ID {did} の形が DOC-{{工程 X・P・R・D・T・B・I・O}}{{2 桁}}[-DS・-IPA・-C1…] でない")
        for x in [did, *map(str, d.get("formerly") or [])]:
            if x in seen and seen[x] != did:
                rep.err("N2", CATALOG, f"成果物 ID {x} が {seen[x]} と重複する")
            seen.setdefault(x, did)


def check_definition_list(repo: Repo, rep: Report):
    """N3 成果物一覧（DOC-X01 の Excel）で「作成する」顧客提示の成果物と、成果物定義書（DOC-X04 の pptx）の一覧表の ID が食い違う。
    どちらか一方がまだ無い（作らないと決めた・まだ生成していない）ときは見ない。"""
    out = repo.root / DP.OUT
    def made(pattern):   # 工程のフォルダの下も見る。名前が _ で始まるフォルダ（取込・社内向け）は見ない
        return sorted(p for p in out.rglob(pattern) if not any(x.startswith("_") for x in p.relative_to(out).parts))
    books = made("DOC-X01_*.xlsx")
    decks = made("DOC-X04_*.pptx")
    if not (books and decks):
        return
    try:
        import openpyxl
        from pptx import Presentation
        import deliverable_spec as DS_
        import tailor
        wb = openpyxl.load_workbook(books[0], read_only=True, data_only=True)
        rows = [[str(c) if c is not None else "" for c in r] for r in wb["成果物一覧"].iter_rows(values_only=True)]
        head = next(i for i, r in enumerate(rows) if "ID" in r and "作成の要否" in r)
        at = {name: rows[head].index(name) for name in ("ID", "作成の要否", "顧客提示", "状態")}
        listed = {r[at["ID"]] for r in rows[head + 1:]   # 要否の欄が空の行（成果物一覧そのもの）は、いつも作る
                  if r[at["ID"]].startswith("DOC-") and r[at["作成の要否"]] not in tailor.CREATE[1:] and r[at["顧客提示"]] != "内部管理"
                  and r[at["状態"]] != "廃止"}
        sure, waiting = set(), set()   # 決まった成果物の一覧と、確定待ち（案が作成する）の一覧
        for sl in Presentation(str(decks[0])).slides:
            for sh in sl.shapes:
                if sh.name in (DS_.OVERVIEW_TABLE, DS_.PENDING_TABLE):
                    for i in range(1, len(sh.table.rows)):
                        did = sh.table.cell(i, 0).text.strip()
                        if sh.name == DS_.OVERVIEW_TABLE:
                            sure.add(did)
                        else:
                            waiting.add(did)
        defined = {x for x in sure | waiting if x.startswith("DOC-")}   # 行が次の枚へ続くときの空の ID の升を除く
    except Exception as ex:   # 読めない生成物は黙って通さない
        rep.err("N3", f"{DP.OUT}/{decks[0].name}", f"成果物一覧と成果物定義書を読めない（{type(ex).__name__}: {ex}）。render.py で作り直す")
        return
    for missing, extra in ((sorted(listed - defined), sorted(defined - listed)),):
        if missing:
            rep.err("N3", f"{DP.OUT}/{decks[0].name}", f"成果物一覧で作成する成果物が定義書に無い（{'・'.join(missing[:6])}）。render.py で作り直す")
        if extra:
            rep.err("N3", f"{DP.OUT}/{decks[0].name}", f"定義書にある成果物を成果物一覧は作成するとしていない（{'・'.join(extra[:6])}）。render.py で作り直す")


def check_definition_decisions(repo: Repo, rep: Report):
    """N6 作成の要否を人が決めていない顧客提示の成果物（成果物定義書の確定待ち）。承認のゲートではエラー。N6.新しい は、新しい版で増えただけの成果物（情報）。"""
    import deliverable_spec as DS_
    import render_forms
    try:
        cat = render_forms.load_catalog(repo.root)[0]
    except Exception:   # 目録が読めないことは N1・N2 が知らせる
        return
    if not any(str(d.get("id")) == DS_.DOC_ID for d in DS_.documents(cat)):
        return
    import tailor
    # 新しい版で増えた成果物は、使い始める（原本を置く）までは知らせるだけにする。版を上げただけの案件の関門を止めない
    used = lambda d: any((repo.root / str(x)).exists() for p in d.get("parts") or [] for x in p.get("expects") or [])   # noqa: E731
    undecided = DS_.pending(cat)
    undecided += [d for d in cat.get("documents") or [] if isinstance(d, dict) and tailor.waiting(d) and d not in undecided]   # 内部管理にしただけの物も、作るかは決まっていない
    fresh = [d for d in undecided if tailor.waiting(d) and not used(d)]
    ids = [str(d["id"]) for d in undecided if d not in fresh]
    if ids:
        rep.warn("N6", "docs/00-project/tailoring.yaml", f"作成の要否を人が決めていない成果物が {len(ids)} 件ある（{'・'.join(ids[:6])}）。"
                 "発注元と決め、tools/tailor.py set で記録する")
    if fresh:
        rep.warn("N6.新しい", "docs/00-project/tailoring.yaml", f"新しい版で増えた成果物のうち、作るかを決めていない物が {len(fresh)} 件ある"
                 f"（{'・'.join(f'{d['id']} {d.get('name', '')}' for d in fresh[:6])}）。決めるまでは作らず、ほかの文書にも載せない。"
                 f"作るなら tools/tailor.py set {fresh[0]['id']} 作成=作成する で記録する")


def check_definitions(repo: Repo, rep: Report):
    """N4 成果物定義書の記載の定義: 案件の原本の形と指す先、定義書に載る成果物の章の定義の抜け。"""
    import customer_words
    import deliverable_spec as DS_
    import render_forms
    import tailor
    rel = DS_.PROJECT_FILE
    catalog = render_forms.load_catalog(repo.root)[0]
    docs = {str(d.get("id")): d for d in DS_.documents(catalog)}
    if DS_.DOC_ID not in docs:
        return
    path = repo.root / rel
    if path.is_file():
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as ex:
            rep.err("N4", rel, f"読めない（{type(ex).__name__}）")
            return
        rows = data.get("documents") if isinstance(data, dict) else None
        if data is not None and not isinstance(rows, list):
            rep.err("N4", rel, "documents の並びが無い")
        for n, row in enumerate(rows if isinstance(rows, list) else [], 1):
            did = str(row.get("id") or "") if isinstance(row, dict) else ""
            if did not in docs:
                rep.err("N4", rel, f"documents の {n} 件目の id が目録に無い（{did or '空'}）")
                continue
            words = customer_words.find(customer_words.values_of(row), repo.root, definition=True)
            if words:
                rep.warn("N4", rel, f"{did} に社内の語がある（{'・'.join(words[:8])}）。定義書は発注元と合意する文書なので中身の言葉で書く")
            numbers = {str(p.get("part")) for p in docs[did].get("parts") or [] if isinstance(p, dict)}
            for p in row.get("parts") or []:
                if not isinstance(p, dict) or not (p.get("part") or p.get("name")):
                    rep.err("N4", rel, f"{did} の章に part（章の番号）も name も無い")
                elif p.get("part") and str(p["part"]) not in numbers:
                    rep.err("N4", rel, f"{did} の章 {p['part']} は目録に無い（足す章は name だけを書く）")
    if docs[DS_.DOC_ID] not in DS_.targets(catalog):
        return
    defs = DS_.definitions(repo.root)
    for d in DS_.targets(catalog):
        did = str(d.get("id"))
        mine = (defs.get(did) or {}).get("parts") or {}
        chapters = [str(p.get("part")) for p in tailor.narrow(d).get("parts") or [] if isinstance(p, dict)]
        missing = [c for c in chapters if not (mine.get(c) or {}).get("items")]
        if missing:
            rep.warn("N4", rel, f"{did} の章 {'・'.join(missing[:6])} に記載の定義が無い（定義書は章の冒頭の文だけになる）")
        elif not chapters and not mine:
            rep.warn("N4", rel, f"{did} に記載の定義が無い（定義書は概要だけになる）")


FIG_KINDS = ("business_overview", "swimlane", "process_map", "states", "architecture", "org", "stakeholders", "influence", "scope", "interfaces",
             "phases", "master_schedule", "gantt", "dev_stages", "dev_environments", "dev_change_flow", "doc_versions", "screen_map", "screen_flow", "estimate", "risks", "rfp", "escalation", "doc_review", "change_flow", "issue_flow", "risk_flow", "review_flow", "subsystems",
             "v_model", "migration", "cutover", "design_screen_flow", "er", "er_physical", "data_flow",
             "environments", "data_areas", "data_area", "mig_tools", "cloud_overview", "system_flow")   # tools/diagrams.py の KINDS と同じ（tests で突き合わせる）


def check_figures(repo: Repo, rep: Report):
    """F1 HTML の文書の章に図も、図が要らない理由も無い / F2 知らない図の種類・figures の形が違う。"""
    for d in (repo.catalog or {}).get("documents") or []:
        if not isinstance(d, dict) or d.get("builtin") or d.get("status") == "廃止":
            continue
        if "html" not in (d.get("formats") or ["html"]):
            continue
        for p in d.get("parts") or []:
            if not isinstance(p, dict):
                continue
            where = f"{CATALOG} {d.get('id')} の章 {p.get('part')}"
            figs = p.get("figures")
            if not figs and not str(p.get("no_figure") or "").strip():
                rep.warn("F1", where, "図（figures）も、図が要らない理由（figures: [] と no_figure）も無い。"
                         "図で全体を見せ、詳細は表で押さえる（どちらか書く）")
            for f in figs or []:
                if not isinstance(f, dict) or str(f.get("kind")) not in FIG_KINDS:
                    rep.warn("F2", where, f"知らない図: {f}（kind は {'・'.join(FIG_KINDS)}）")


# ── 図の元（業務の流れ・短い名前・費用）。形は req-docs の schemas.md ──
FLOW_KINDS = {"start", "task", "decision", "system", "document", "external", "end",
              "開始", "作業", "判断", "システム", "帳票", "文書", "外部", "連携", "終了"}
FLOW_MEANS = {"manual", "screen", "auto", "external", "paper", "phone", "fax", "email"}
LABEL_MAX, LONG_TEXT = 20, 40
LABEL_FIELDS = {   # ファイル → (行の置き場所, 全文の項目)
    "business-requirements.yaml": [("processes.flow", ("step",))],
    "architecture.yaml": [("items", ("name", "choice"))],
    "stakeholders.yaml": [("items", ("role",)), ("meetings", ("name",)), ("communication", ("what",))],
    "risks.yaml": [("items", ("text",))],
    "plan.yaml": [("schedule", ("task",))],
    "rfp-items.yaml": [("items", ("text",))],
    "scope.yaml": [("in_scope", ("item",)), ("out_of_scope", ("item",)), ("questions", ("question",))],
}


def _s(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


BO_HOW = {
    "name": "business-requirements.yaml の overview.system に呼び名を書く",
    "party": "機能要件の counterpart に相手を書く",
    "dir": "機能要件の direction（in・out・both）を書く",
    "what": "overview.links に渡すもの（what）を書く。分からなければ問合せにする（推して書かない）",
    "end": "overview.links の端を ID か、parties・外のシステムの名前にそろえる",
}


def check_overview(repo: "Repo", rep: Report):
    """BO1 業務全体図（DOC-R01 の 3 章の最初の図）に要る項目が原本に無い（警告）。判定は図の下の注記と同じ business_overview.gaps。"""
    doc = repo.r("business-requirements.yaml")
    if not isinstance(doc, dict) or not doc.get("processes"):
        return
    import business_overview as BO
    import diagrams as DG
    data = {k[:-5]: v for k, v in repo.req.items()}
    DG.set_people(data)
    m = BO.model(data, DG.flow_model)
    if not m or not m["procs"]:
        return
    where = repo.rp("business-requirements.yaml")
    for kind, head, items in BO.gaps(m):
        shown = "・".join(f"{n}（{i}）" if i else n for n, i in items[:8]) + ("、ほか" if len(items) > 8 else "")
        rep.warn("BO1", where, f"業務全体図: {head}" + (f"（{len(items)} 件: {shown}）" if items else "") + f"。{BO_HOW[kind]}")


def check_system_flow(repo: "Repo", rep: Report):
    """SF1 システム化業務フロー（DOC-R02。業務の全体）で業務が抜ける・1 つの業務の段が 1 枚に入らない（警告）。"""
    doc = repo.r("business-requirements.yaml")
    if not isinstance(doc, dict) or not doc.get("processes"):
        return
    import diagrams as DG
    import system_flow as SF
    data = {k[:-5]: v for k, v in repo.req.items()}
    DG.set_people(data)
    for msg in SF.overview_problems(data):
        rep.warn("SF1", repo.rp("business-requirements.yaml"), f"システム化業務フロー（全体）: {msg}")


def external_names(repo: "Repo") -> set[str]:
    """外部のシステムの名前（業務の流れの actor に ID でなく名前で書かれたときに照らす）。"""
    names: set[str] = set()
    for fn in items_of(repo.r("functional-requirements.yaml")):
        if str(fn.get("kind")) != "外部IF":
            continue
        nm = _s(fn.get("counterpart")) or _s(re.split(r"からの|への|との", _s(fn.get("name")))[0])
        if nm:
            names.add(nm)
        party = naming.external_if(fn)["party"]
        if party:
            names.add(party)
    for name in ("architecture.yaml",):
        for doc in (repo.r(name), repo.d(name)):
            for ar in items_of(doc):
                if ar.get("name"):
                    names.add(_s(ar["name"]))
    return names


def check_revisions(repo: Repo, rep: Report, release: str | None, gate_name: str | None):
    """E4 改版の記録: 2 版目からの改訂の種別・理由・承認者・改版者・改版した所・レビュー者の欠け（作業中は警告・承認の直前はエラー）と、
    誤字・体裁だけと書いた版の行や数字・ID の差、人でない名前、参画者の表に無い ID（いつもエラー）。"""
    if revisions.problems(repo.root):
        return   # 形の問題は check_doc_structure が出す
    people = {str(i.get("id")): i for i in items_of(repo.r("stakeholders.yaml"))}
    for hard, msg in revisions.gate_problems(repo.root, revisions.load(repo.root), people, release, gate_name):
        (rep.err if hard else rep.warn)("E4", revisions.FILE, msg)
    for how, msg in revisions.people_problems(repo.root, revisions.load(repo.root), people, release, gate_name):
        (rep.err if how == revisions.WRONG else rep.warn)("E4", revisions.FILE, msg)


def check_doc_structure(repo: Repo, rep: Report):
    """E1 目的・読む人が無い / E2 HTML の章に冒頭の文が無い / E3 feeds の行き先が目録に無い（オーナー 2026-12-20）/
    E4 改版の記録が読めない・形が違う（エラー）。"""
    for msg in revisions.problems(repo.root):
        rep.err("E4", revisions.FILE, f"改版の記録の問題: {msg}。このままでは全文書の改版履歴に変更の概要と人の名前が出ない")
    docs = [d for d in (repo.catalog or {}).get("documents") or [] if isinstance(d, dict)]
    ids = {str(d.get("id")) for d in docs}
    for d in docs:
        if d.get("builtin") or d.get("status") == "廃止":
            continue
        where = f"{CATALOG} {d.get('id')}"
        lack = [k for k in ("purpose", "readers") if not d.get(k)]
        if lack:
            rep.warn("E1", where, f"{'・'.join(lack)} が無い。文書の冒頭の「この文書について」（なぜあるか・誰が読むか）が書けない")
        if "html" in (d.get("formats") or ["html"]):
            for p in d.get("parts") or []:
                if isinstance(p, dict) and not str(p.get("lead") or "").strip():
                    rep.warn("E2", f"{where} の章 {p.get('part')}", "冒頭の文（lead: この章で何を言うか・どう読むかの 1〜3 文）が無い")
        for f in d.get("feeds") or []:
            to = f.get("to") if isinstance(f, dict) else f
            if str(to) not in ids:
                rep.warn("E3", where, f"feeds の行き先 {to} が目録に無い（成果物の関連の図に線を引けない）")


def check_flows(repo: "Repo", rep: Report):
    """P1 業務の流れ（flow）の形が壊れている（エラー）/ P2 誰が・きっかけ・終わりが分からない（警告）。

    図（tools/diagrams.py の flow_model）と同じ読み方: 行き先は branch と next、どちらも無ければ並びの次。
    行き先は S08・BP-01-S08・8・outcomes の ID で書ける。start が無ければ最初の手順から始まる。
    """
    where = repo.rp("business-requirements.yaml")
    doc = repo.r("business-requirements.yaml")
    procs = [b for b in (doc.get("processes") or [] if isinstance(doc, dict) else []) if isinstance(b, dict)]
    exts = external_names(repo)
    fr_doc = repo.r("functional-requirements.yaml")
    screen_ids = {_s(x.get("id")) for x in (fr_doc.get("screens") or [] if isinstance(fr_doc, dict) else []) if isinstance(x, dict)}
    entities = items_of(repo.r("data-model.yaml"))
    data_ids = {_s(x.get("id")) for x in entities}
    data_names = {_s(x.get("name")) for x in entities} - {""}
    ov = doc.get("overview") if isinstance(doc, dict) else None   # 業務全体図のやり取り。行き先（to）の ID は Y3 の共通の確認が見る
    for ln in (ov.get("links") or [] if isinstance(ov, dict) else []):
        src = _s(ln.get("from")) if isinstance(ln, dict) else ""
        if ID_RE.fullmatch(src) and not repo.exists(src):
            rep.err("Y3", where, f"overview.links の from の {src} が見つからない")
    for bp in procs:
        flow = [s for s in (bp.get("flow") or []) if isinstance(s, dict)] if isinstance(bp.get("flow"), list) else []
        bid = _s(bp.get("id"))
        if not flow:
            # 図は to_be の文から推して作るしかなく、開始・終了・担当・手段が「不明」、箱は文が入らず番号と ID になる
            rep.warn("P2", where, f"{bid} に手順の流れ（flow）が無い（図が文から推した形になり、箱が番号と ID だけになる）")
            continue
        outcomes = {_s(o.get("id")) for o in (bp.get("outcomes") or []) if isinstance(o, dict) and o.get("id")}
        if not _s(bp.get("trigger")):
            rep.warn("P2", where, f"{bid} に flow があるが、開始のきっかけ（trigger）が無い")
        if not outcomes:
            rep.warn("P2", where, f"{bid} に flow があるが、終了の一覧（outcomes）が無い")
        phases = [p for p in (bp.get("phases") or []) if isinstance(p, dict)] if isinstance(bp.get("phases"), list) else []
        ph_keys = {_s(p.get("id")) for p in phases} | {_s(p.get("name")) for p in phases}
        if not phases:
            rep.warn("P2", where, f"{bid} に業務の区分（phases: 見積・受注・出荷 など）が無い（図の上の横軸が業務の名前だけになる）")
        ph_ids = [_s(p.get("id")) for p in phases if p.get("id")]
        for dup in sorted({x for x in ph_ids if ph_ids.count(x) > 1}):
            rep.err("P1", where, f"{bid} の業務の区分 {dup} が 2 つある")
        if phases and not _s(flow[0].get("phase")):
            rep.warn("P2", where, f"{bid} の最初の手順に業務の区分（phase）が無い（後の手順は直前の区分を受け継ぐので、最初は書く）")
        for st in flow:
            ph = _s(st.get("phase"))
            if ph and phases and ph not in ph_keys:
                rep.err("P1", where, f"{_s(st.get('id'))} の phase「{ph}」が {bid} の phases に無い")
        for nx in (bp.get("next_process") or []) if isinstance(bp.get("next_process"), list) else [bp.get("next_process")] if bp.get("next_process") else []:
            if not any(_s(x.get("id")) == _s(nx) for x in procs):
                rep.err("P1", where, f"{bid} の next_process「{nx}」が業務（processes）に無い")
        no_of: dict[int, str] = {}
        keys: list[str] = []
        for i, st in enumerate(flow, 1):
            m = re.search(r"S(\d+)$", _s(st.get("id")))
            no = int(m.group(1)) if m else i
            key = _s(st.get("id")) or f"{bid} の {i} 番目"
            if no in no_of:
                rep.err("P1", where, f"{bid} の手順の番号 S{no:02d} が 2 つある（{no_of[no]}・{key}）")
            no_of[no] = key
            keys.append(key)

        def resolve(ref):
            r = _s(ref)
            if r in outcomes:
                return "OUT:" + r
            m = re.search(r"S(\d+)$", r)
            if m:
                return no_of.get(int(m.group(1)))
            if r.isdigit():
                return no_of.get(int(r))
            return None

        out: dict[str, list[str]] = {}
        ends: set[str] = set()
        for i, st in enumerate(flow):
            key = keys[i]
            kind = _s(st.get("kind")).lower()
            if kind and kind not in FLOW_KINDS:
                rep.err("P1", where, f"{key} の kind「{st.get('kind')}」を知らない（{' / '.join(sorted(k for k in FLOW_KINDS if k.isascii()))}）")
            means = _s(st.get("means")).lower()
            if means and means not in FLOW_MEANS:
                rep.err("P1", where, f"{key} の means「{st.get('means')}」を知らない（{' / '.join(sorted(FLOW_MEANS))}）")
            for field, known, word in (("screen", screen_ids, "画面（機能要件の screens）"), ("data", data_ids, "データ（データモデル）")):
                for v in st.get(field) if isinstance(st.get(field), list) else [st[field]] if st.get(field) else []:
                    if re.fullmatch(id_shapes.of("SC", "CE"), _s(v)) and _s(v) not in known:   # data は名前でも書ける
                        rep.err("P1", where, f"{key} の {field}「{v}」が{word}に無い")
                    elif field == "screen" and not re.fullmatch(id_shapes.of("SC"), _s(v)):
                        rep.err("P1", where, f"{key} の screen は画面の ID（SC-NN）で書く（「{v}」）")
                    elif field == "data" and data_names and not re.fullmatch(id_shapes.of("CE"), _s(v)) and _s(v) not in data_names:
                        rep.err("P1", where, f"{key} の data「{v}」が{word}の名前に無い（図にそのまま出る）")
            if means in ("screen", "auto") and empty(st.get("fn")):
                rep.err("P1", where, f"{key} は means が {means} だが、どの機能か（fn）が無い")
            branches = [b for b in (st.get("branch") or []) if isinstance(b, dict)] if isinstance(st.get("branch"), list) else []
            if kind in ("decision", "判断") and len(branches) < 2:
                rep.err("P1", where, f"{key} は分かれ目（decision）だが、出口（branch の when・to）が {len(branches)} 本しか無い（2 本以上）")
            for b in branches:
                if not _s(b.get("when")):
                    rep.err("P1", where, f"{key} の分かれ目の出口（to: {b.get('to')}）に条件（when）が無い")
            targets = [b.get("to") for b in branches] + list(st.get("next") if isinstance(st.get("next"), list) else [st.get("next")] if st.get("next") else [])
            nxt = []
            for t in targets:
                r = resolve(t)
                if r is None:
                    rep.err("P1", where, f"{key} の行き先「{t}」が、この業務の手順にも outcomes にも無い")
                elif r.startswith("OUT:"):
                    ends.add(key)
                else:
                    nxt.append(r)
            if kind in ("end", "終了"):
                ends.add(key)
                oc = _s(st.get("outcome"))
                if oc and oc not in outcomes:
                    rep.err("P1", where, f"{key} の outcome「{oc}」が {bid} の outcomes に無い")
            elif not targets and i + 1 < len(flow):
                nxt.append(keys[i + 1])
            elif not targets:
                rep.err("P1", where, f"{key} は最後の手順だが、終了（kind: end か outcomes への next）につながっていない")
            out[key] = nxt
            actor = _s(st.get("actor") or st.get("by"))
            if actor:
                if re.fullmatch(id_shapes.of("SH", "AR"), actor):
                    if not repo.exists(actor):
                        rep.warn("P2", where, f"{key} の actor {actor} が、ステークホルダー一覧・全体図に無い")
                elif not any(actor in n or n in actor for n in exts):
                    rep.warn("P2", where, f"{key} の actor「{actor}」が SH・AR の ID でも、外部のシステムの名前（外部IF の相手・AR の名前）でもない")
            elif kind not in ("start", "開始", "end", "終了"):
                rep.warn("P2", where, f"{key} に誰がやるか（actor）が無い（図では「未定」のレーンに置く）")
        starts = [k for k, st in zip(keys, flow) if _s(st.get("kind")).lower() in ("start", "開始")] or keys[:1]
        seen, stack = set(starts), list(starts)
        while stack:
            for n in out.get(stack.pop(), []):
                if n not in seen:
                    seen.add(n)
                    stack.append(n)
        lost = [k for k in keys if k not in seen]
        if lost:
            rep.err("P1", where, f"{bid} の開始から辿れない手順: {', '.join(lost)}")
        back: dict[str, set[str]] = {}
        for a, bs in out.items():
            for b in bs:
                back.setdefault(b, set()).add(a)
        good, stack = set(ends), list(ends)
        while stack:
            for a in back.get(stack.pop(), ()):
                if a not in good:
                    good.add(a)
                    stack.append(a)
        stuck = [k for k in keys if k not in good]
        if stuck:
            rep.err("P1", where, f"{bid} の終了へ辿り着けない手順: {', '.join(stuck)}（輪になっているか、終了が無い）")


def check_states(repo: "Repo", rep: Report):
    """P2 状態の遷移の判断（decision）の書き方（警告）。同じ from・同じ decision の行が 1 つの判断になり、
    各行の when が、出口ごとの条件になる（図では矢印の［ ］の中、Excel の「状態」のシートでは条件の列）。"""
    where = repo.rp("business-requirements.yaml")
    doc = repo.r("business-requirements.yaml")
    for bp in (doc.get("processes") or [] if isinstance(doc, dict) else []):
        st = bp.get("states") if isinstance(bp, dict) else None
        if not isinstance(st, dict):
            continue
        bid = _s(bp.get("id"))
        groups: dict[tuple[str, str], list[dict]] = {}
        for t in st.get("transitions") or []:
            if not isinstance(t, dict) or not _s(t.get("decision")):
                continue
            groups.setdefault((_s(t.get("from")), _s(t.get("decision"))), []).append(t)
            if not _s(t.get("when")):
                rep.warn("P2", where, f"{bid} の状態の遷移 {_s(t.get('from'))} → {_s(t.get('to'))} に判断（decision）があるが、"
                                      "条件（when）が無い（図の矢印の［ ］の中が空になる）")
        for (a, q), rows in groups.items():
            if len({_s(t.get("to")) for t in rows}) < 2:
                rep.warn("P2", where, f"{bid} の状態の遷移 {a} の判断「{q}」の出口が 1 つしか無い"
                                      "（行き先が 1 つなら判断にしない。ほかの行き先の行に同じ decision を書く）")


def check_state_figs(repo: "Repo", rep: Report):
    """P3 状態遷移図（業務の対象ごとに 1 枚）の材料と形。推したこと・長い字・枚を分けたこと・関わる機能の空きは知らせるだけ（優先度は低）、業務どうしの食い違いは優先度が中、
    線が箱や字にかかる・矢印の数が遷移の数と違う・同じ状態の箱が 2 つある・配置の途中で止まるのはエラー（道具の誤り。tools/state_fig.py）。
    図に入り切らない対象は表の枚になる。段階に分けた・表の枚にしたことは、図 1 枚にするための直し方を添えて知らせる。"""
    where = repo.rp("business-requirements.yaml")
    doc = repo.r("business-requirements.yaml")
    if not isinstance(doc, dict):
        return
    bug = "（道具の誤り。原本は直さなくてよい）"
    for m in state_fig.subjects(doc):
        shs = state_fig.sheets(m, *state_fig.SIZE)
        for n in m["notes"] + state_fig.fit_notes(m, shs):
            msg = f"{m['of']}の状態遷移図（{n['kind']}）: {n['text']}"
            if n["kind"] == "食い違い":       # 仕様の誤り。直すか、残す理由を書く
                rep.warn("P3.食い違い", where, msg)
            else:
                rep.warn("P3", where, msg)
        for sh in shs:
            if sh.get("error"):
                rep.err("P3", where, f"{m['of']}の状態遷移図の配置が途中で止まり、表の枚にした: {sh['error']}{bug}")
            for x in state_fig.problems(sh):
                rep.err("P3", where, f"{state_fig.heading(m, sh)}: {x}{bug}")
        drawn = sum(ln["count"] for sh in shs for ln in sh["lines"]) + sum(bool(r[1]) for sh in shs for r in sh.get("rows", []))
        if m["order"] and drawn != len(m["edges"]):
            rep.err("P3", where, f"{m['of']}の状態遷移図の矢印 {drawn} 本が、原本の遷移 {len(m['edges'])} 本と違う{bug}")
    fr = repo.r("functional-requirements.yaml")
    empty: dict[str, list[str]] = {}
    total: dict[str, int] = {}
    for r in req_model.state_rows(doc, fr if isinstance(fr, dict) else None):
        total[r["of"]] = total.get(r["of"], 0) + 1
        if not r["fns"]:
            empty.setdefault(r["of"], []).append(f"{r['from'] or state_fig.START} → {r['to']}（{r['process']}）")
    for of, rows in empty.items():
        rep.warn("P3", where, f"{of}の状態の表で、関わる機能が空の遷移が {total[of]} 行のうち {len(rows)} 行ある。遷移に機能（fn）を書く: " + "、".join(rows))


def check_labels(repo: "Repo", rep: Report):
    """S1 図に出す短い名前（label）が長い / 長い文に label が無い（図の箱が大きくなる）。業務フローの手順はエラー（箱が番号と ID だけになる）。"""
    for name, places in LABEL_FIELDS.items():
        docs = [(repo.rp(name), repo.r(name))] + ([(repo.dp(name), repo.d(name))] if repo.d(name) else [])
        for where, doc in docs:
            if not isinstance(doc, dict):
                continue
            long_ids: list[str] = []
            flow_ids: list[str] = []
            for place, fields in places:
                rows: list = []
                if place == "processes.flow":
                    for bp in doc.get("processes") or []:
                        if isinstance(bp, dict) and isinstance(bp.get("flow"), list):
                            rows += bp["flow"]
                else:
                    rows = doc.get(place) or [] if isinstance(doc.get(place), list) else []
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    rid = _s(row.get("id") or row.get("wbs") or row.get(fields[0]))[:24]
                    lab = _s(row.get("label"))
                    if lab and len(lab) > LABEL_MAX:
                        rep.warn("S1", where, f"{rid} の label が {len(lab)} 字（{LABEL_MAX} 字まで）: {lab}")
                    if place == "processes.flow" and not lab and any(len(_s(row.get(f))) > LABEL_MAX for f in fields):
                        # 業務フローの箱・業務の全体の流れのセルは label が無いと番号と ID だけになる（オーナー指摘 2026-12-19）
                        flow_ids.append(rid)
                    elif not lab and any(len(_s(row.get(f))) > LONG_TEXT for f in fields):
                        long_ids.append(rid)
            if flow_ids:
                rep.err("S1", where, f"業務フローの手順で {LABEL_MAX} 字を超える文に図の短い名前（label）が無い行が {len(flow_ids)} 件"
                        f"（{', '.join(flow_ids[:8])}{' ほか' if len(flow_ids) > 8 else ''}）。図の箱が番号と ID だけになる")
            if long_ids:
                rep.warn("S1", where, f"{LONG_TEXT} 字を超える文に図の短い名前（label）が無い行が {len(long_ids)} 件"
                         f"（{', '.join(long_ids[:8])}{' ほか' if len(long_ids) > 8 else ''}）。図の箱が大きくなる")


def check_costs(repo: "Repo", rep: Report, release: str | None):
    """K1 費用の行（costs）の金額が合わない・根拠が無い・為替の前提が無い・仮のままフェーズゲート。"""
    where = repo.rp("estimate.yaml")
    doc = repo.r("estimate.yaml")
    if not isinstance(doc, dict):
        return
    basis_conf = doc.get("cost_basis") if isinstance(doc.get("cost_basis"), dict) else {}
    tentative: list[str] = []
    usd = False
    for ct in doc.get("costs") or []:
        if not isinstance(ct, dict):
            continue
        cid = _s(ct.get("id")) or "?"
        import estimate
        dollar = ct.get("currency") == "USD"
        for key in ("amount", "unit_price"):
            v = ct.get(key)
            if isinstance(v, str) and estimate.yen_value(v, dollar) is None and not re.match(r"\s*(TBD|未定|未確定)", v) \
                    and (re.search(r"\d", v) or estimate.read_monthly(v) is None):
                rep.warn("K1", where, f"{cid} の {key}「{v}」は数として読めないので、合計に入らない。税抜の数で書く")
        up, amt = (estimate.yen_value(ct.get(k), dollar) for k in ("unit_price", "amount"))
        q = ct.get("quantity")
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (up, q, amt)) and abs(up * q - amt) > 0.5:
            rep.err("K1", where, f"{cid} の金額 {amt:,} が 単価 {up:,} × 数量 {q:,} = {up * q:,.0f} と合わない")
        if _s(ct.get("kind")) in ("月額", "年額") and empty(ct.get("basis")):
            rep.warn("K1", where, f"{cid}（{_s(ct.get('item'))}・{_s(ct.get('kind'))}）に試算の根拠（basis: 料金表か料金計算の URL・取得日・前提の利用量）が無い")
        if _s(ct.get("status")) == "仮":
            tentative.append(cid)
        if re.search(r"USD|ドル|\$", _s(ct.get("basis"))):
            usd = True
    fx = basis_conf.get("fx")
    if usd and (not isinstance(fx, dict) or empty(fx.get("usd_jpy")) or empty(fx.get("as_of"))):
        rep.warn("K1", where, "ドル建ての根拠があるが、為替の前提（cost_basis.fx の usd_jpy・as_of）が無い")
    if release and tentative:
        rep.warn("K1", where, f"費用が仮のままフェーズゲートに進む行が {len(tentative)} 件（{', '.join(tentative[:8])}）。"
                 "承認の前に確定するか、仮のままでよいことを決定の記録に残す")


RATE_XML = re.compile(r"^(ppt/slides/slide\d+\.xml|ppt/notesSlides/.*\.xml|word/(document|header\d*|footer\d*)\.xml|"
                      r"xl/sharedStrings\.xml|xl/worksheets/sheet\d+\.xml)$")


def _out_text(p: pathlib.Path) -> str:
    """生成物の文（HTML はタグを除く。Office のファイルは本文の XML の文字）。"""
    import zipfile
    if p.suffix == ".html":
        return re.sub(r"<[^>]+>", " ", p.read_text(encoding="utf-8", errors="ignore"))
    try:
        with zipfile.ZipFile(p) as z:
            return " ".join(re.sub(r"<[^>]+>", " ", z.read(n).decode("utf-8", "ignore")) for n in z.namelist() if RATE_XML.match(n))
    except (zipfile.BadZipFile, OSError):
        return ""


def check_kickoff(repo: "Repo", rep: Report, release):
    """PK1〜PK8 PJ 開始前の取り決め（tools/kickoff.py）。PK4（社内だけの値の混入）と PK6〜PK8（参画者の名前と連絡先）はいつも、ほかは取り決めの原本がある案件だけ見る
    （原本が空・辞書でない・YAML として読めないときも PK1。独立レビュー F2）。知らせ（info）は数に入れない。"""
    import kickoff
    for level, code, msg in kickoff.exposure(repo.root):
        (rep.err if level == "error" else rep.warn)(code, msg.split(":")[0], msg)
    if not (repo.root / kickoff.FILE).exists():   # 取り決めの無い案件も、参画者の表の名前は見る（独立レビュー T1）
        for level, code, msg in kickoff.name_findings(repo.root):
            if level != "info":
                (rep.err if level == "error" else rep.warn)(code, "docs/01-requirements/02-business/stakeholders.yaml", msg)
        return
    doc = kickoff.load(repo.root)
    for level, code, msg in kickoff.check(doc, kickoff.load_checklist(repo.root), repo.root, release=release):
        if level == "info":
            continue
        (rep.err if level == "error" else rep.warn)(code, kickoff.FILE, msg)


def check_plan_review(repo: "Repo", rep: Report):
    """PV1〜PV14 計画の見直し（tools/plan_review.py）。見直しの記録の原本がある案件だけ見る。"""
    import plan_review
    if (repo.root / plan_review.FILE).exists():
        for level, code, msg in plan_review.check(repo.root):
            (rep.err if level == "error" else rep.warn)(code, plan_review.FILE, msg)


def check_rate_exposure(repo: "Repo", rep: Report):
    """K5 客先向けの文書に単金が出ている（オーナー指摘 2026-12-20「単金は開発側の内部の管理。PJ 計画には載せない」）。
    見積の原本のうち客先向けの文書に出る文（社内だけの節と method.day_rate・internal_notes を除く）と、deliverables/ の生成物
    （名前が _ で始まる社内向けのファイルとフォルダを除く）から、単金の言い方と単金の数（役割ごとの単金・その日割り・1 人日の単価・
    人の作業の費用の単価）を探す。客先にも出している費用の数と同じ数は見分けられないので数えない。"""
    import estimate
    where = repo.rp("estimate.yaml")
    doc = repo.r("estimate.yaml")
    est = doc if isinstance(doc, dict) else {}
    values = estimate.public_values(est)   # 公開の関門（tools/tailor.py の public_gate）と同じ判定
    for w, t in estimate.customer_texts(est):
        hits = estimate.rate_hits(t, values)
        if hits:
            rep.err("K5", where, f"{w}: 客先向けの文書（PJ 計画書）に出る文に単金がある（{'・'.join(dict.fromkeys(hits))}）。"
                                 "社内だけの前提は method.internal_notes に移す（社内用の見積内訳に出る）")
    out = repo.root / DP.OUT
    if not out.is_dir():
        return
    import tailor
    inner = {str(d.get("id")) for d in (repo.catalog or {}).get("documents") or []   # 公開に出すと決めた社内向けの文書は単金を見る（rev107 の指摘 3）
             if isinstance(d, dict) and tailor.internal(d) and not tailor.published(d)}
    opened = {str(d.get("id")) for d in (repo.catalog or {}).get("documents") or []
              if isinstance(d, dict) and tailor.internal(d) and tailor.published(d)}
    for p in sorted(out.rglob("*")):
        if not p.is_file() or p.suffix not in (".html", ".pptx", ".docx", ".xlsx") or p.name.startswith(("_", "~$")):
            continue
        if p.name.split("_")[0] in inner:   # 公開に出ない社内向けの文書（非公開のサイトでだけ載るものを含む）は外す
            continue
        rel = p.relative_to(out)
        if any(x.startswith("_") for x in rel.parts[:-1]):
            continue
        if p.name.split("_")[0] in opened:     # 公開に出す社内向けの文書は、出してよいと分かる金額だけを通す（公開の関門と同じ判定）
            hits = estimate.public_hits(repo.root, p.read_text(encoding="utf-8", errors="ignore") if p.suffix == ".html" else _out_text(p))
        else:
            hits = estimate.rate_hits(_out_text(p), values)
        if hits:
            rep.err("K5", f"{DP.OUT}/{rel.as_posix()}", f"客先向けの文書に単金が出ている（{'・'.join(list(dict.fromkeys(hits))[:4])}）。"
                                                           "原本の文を直して作り直す（単金は社内用の見積内訳 DOC-P90 にだけ出す）")


def check_estimate_basis(repo: "Repo", rep: Report):
    """K2 単金の無い役割 / K3 作業日数の無い作業の種類 / K4 見積の前提の規模と原本の件数の食い違い。
    estimate.yaml に rates・work_days・scope_basis（tools/estimate.py の節）があるときだけ見る。"""
    import estimate   # tools/estimate.py（算出と同じ数え方で見る）
    where = repo.rp("estimate.yaml")
    doc = repo.r("estimate.yaml")
    if not isinstance(doc, dict) or not any(k in doc for k in ("rates", "work_days", "scope_basis")):
        return
    types = estimate.types_of(doc)
    rates = estimate.rate_per_day(doc)
    sizes = estimate.size_of(doc)
    # K2 単金
    if types and "rates" not in doc:
        rep.err("K2", where, "作業日数（work_days）はあるが単金（rates）が無い。estimate.py rates set で役割ごとの単金を入れる")
    elif types:
        missing: dict[str, list[str]] = {}
        for t in types:
            share = estimate.role_share(t)
            if not share:
                rep.err("K2", where, f"作業の種類 {_s(t.get('key'))} に役割（role / roles）が無い（単金を当てられない）")
            for role in share:
                if role not in rates:
                    missing.setdefault(role, []).append(_s(t.get("key")))
        for role, keys in missing.items():
            rep.err("K2", where, f"役割「{role}」の単金が無い（{', '.join(keys[:5])}{' ほか' if len(keys) > 5 else ''} が使う）")
    # K3 作業日数
    steps = [str(s) for s in ((doc.get("work_days") or {}).get("steps") or estimate.STEPS)] if isinstance(doc.get("work_days"), dict) else estimate.STEPS
    used_units = set()
    keys_seen: set[str] = set()
    for t in types:
        key = _s(t.get("key")) or "?"
        if key in keys_seen:
            rep.err("K3", where, f"作業の種類 {key} が 2 つある")
        keys_seen.add(key)
        if estimate.num(t.get("ratio")) is not None:
            continue
        unit_days, st = estimate.per_unit(t)
        if unit_days is None:
            rep.err("K3", where, f"作業の種類 {key} に作業日数（per_unit）が無い")
        for s in st:
            if s not in steps:
                rep.warn("K3", where, f"作業の種類 {key} の内訳「{s}」が WBS の L6 の名前（{'・'.join(steps)}）に無い")
        size = _s(t.get("size")) or estimate.FIXED
        if size != estimate.FIXED:
            used_units.add(size)
            if size not in sizes:
                rep.err("K3", where, f"作業の種類 {key} の規模の単位「{size}」の数が見積の前提（scope_basis）に無い")
    if types:
        for r in estimate.size_rows(doc):
            u = _s(r.get("unit"))
            if u and u not in used_units:
                rep.warn("K3", where, f"見積の前提の規模「{u}」を使う作業の種類が無い（作業日数が無いので費用に入らない）")
    plan = repo.r("plan.yaml")
    sched = [r for r in (plan.get("schedule") or []) if isinstance(r, dict)] if isinstance(plan, dict) else []
    l1_rows = [r for r in sched if "." not in _s(r.get("wbs")) and _s(r.get("wbs"))]
    l1 = [_s(r.get("task")) for r in l1_rows]
    l1_no = {_s(r.get("task")): _s(r.get("wbs")) for r in l1_rows}   # 作業の種類の phase は L1 の名前（前方一致）か番号で受ける
    l5 = set(estimate.l6_names(plan))
    phases = {_s(t.get("phase")) for t in types if _s(t.get("phase"))}
    if l1:
        for ph in sorted(phases):
            if not any(name == ph or name.startswith(ph) or l1_no.get(name) == ph for name in l1):
                rep.warn("K3", where, f"作業の種類のフェーズ「{ph}」が WBS の L1（{'・'.join(n[:12] for n in l1[:8])}）に無い（WBS と突き合わせられない）")
        for name in l1:
            if phases and not any(name == ph or name.startswith(ph) or l1_no.get(name) == ph for ph in phases) and not re.search(r"提案|契約", name):
                rep.warn("K3", where, f"WBS の L1「{name[:20]}」に当たる作業の種類が無い（作業日数が無いので算出に入らない）")
    for s in sorted(l5 - set(steps)):
        rep.warn("K3", where, f"WBS の L6「{s}」に当たる作業日数の内訳が無い（作業日数の L6 の名前 work_days.steps に無い）")
    # K4 前提の規模と原本の件数
    counted = estimate.count_sizes(repo.r("functional-requirements.yaml"))
    sb = doc.get("scope_basis")
    if types and not isinstance(sb, dict):
        rep.warn("K4", where, "見積の前提（何画面・何機能分の見積か。scope_basis）が無い。estimate.py sizes --update で数える")
        return
    if not isinstance(sb, dict):
        return
    if empty(sb.get("change_note")):
        rep.warn("K4", where, "見積の前提に、承認の後に増える画面・機能の扱い（会議体で認識を合わせ、変更管理台帳で管理し、追加の費用になる場合がある旨。change_note）が無い")
    import plan_review
    replan = plan_review.scope_moved(repo.root) if (repo.root / plan_review.FILE).exists() else {}   # 承認した前提のまま一覧が変わった単位は、計画の見直し（PV4）が言う
    for r in estimate.size_rows(doc):
        u = _s(r.get("unit"))
        held = estimate.num(r.get("count"))
        if u in counted and u not in replan and held is not None and held != counted[u][0]:
            rep.warn(
                "K4", where, f"見積の前提の{u}の数 {held:g} が、{counted[u][1]}の件数 {counted[u][0]} と食い違う（estimate.py sizes --update で数え直す）")
        if r.get("override") is not None and empty(r.get("reason")):
            rep.warn("K4", where, f"見積の前提の{u}の数を手で上書きしている（{r.get('override')}）が、理由（reason）が無い")
        if held is None and r.get("override") is None:
            rep.warn("K4", where, f"見積の前提の{u}の数が決まっていない（estimate.py sizes set で決める）")


MONTH_RE = re.compile(r"^(\d{4})-(\d{1,2})")


def _month(v):
    m = MONTH_RE.match(_s(v))
    return int(m.group(1)) * 12 + int(m.group(2)) - 1 if m else None


def check_master_schedule(repo: "Repo", rep: Report):
    """J1 大日程（plan.yaml の master_schedule）の期間が逆・WBS に無い / J2 範囲の外・TBD に問合せが無い。"""
    where = repo.rp("plan.yaml")
    doc = repo.r("plan.yaml")
    ms = doc.get("master_schedule") if isinstance(doc, dict) else None
    if not isinstance(ms, dict):
        return
    wbs = {_s(r.get("wbs")) for r in (doc.get("schedule") or []) if isinstance(r, dict)}
    lo, hi = _month(ms.get("from")), _month(ms.get("to"))
    for ph in ms.get("phases") or []:
        if not isinstance(ph, dict):
            continue
        pid = _s(ph.get("id") or ph.get("name")) or "?"
        a, b = _month(ph.get("start")), _month(ph.get("end"))
        if a is not None and b is not None and a > b:
            rep.err("J1", where, f"大日程の {pid} の始め {ph.get('start')} が終わり {ph.get('end')} より後")
        for w in ph.get("wbs") or []:
            if wbs and _s(w) not in wbs:
                rep.err("J1", where, f"大日程の {pid} の wbs「{w}」が schedule に無い")
        if (lo is not None and a is not None and a < lo) or (hi is not None and b is not None and b > hi):
            rep.warn("J2", where, f"大日程の {pid}（{ph.get('start')}〜{ph.get('end')}）が表の範囲 {ms.get('from')}〜{ms.get('to')} の外にはみ出す")
        if (a is None or b is None) and empty(ph.get("inquiry")) and empty(ph.get("question")):
            rep.warn("J2", where, f"大日程の {pid} の月が TBD だが、止めている問合せ（inquiry）・未決（question）が無い")


def check_onboarding(repo: "Repo", rep: Report):
    """OB1 案件概要（DOC-X05）の 2・3・8・9 章の元の欄の欠け / OB2 質問の窓口・決定の根拠の欠け / OB5 影響の要確認の組の残り。
    中身は tools/onboarding.py の findings（案件概要の頁と同じ判定）。重さは check-levels.yaml。"""
    import onboarding
    srcs, _project = onboarding.load_sources(repo.root)
    for code, where, msg in onboarding.findings(srcs):
        rep.warn(code, where, msg)


def check_pj_manage(repo: "Repo", rep: Report, release: str | None):
    """O1 PJ の目標と達成基準 / O2 PJ の運営 / O3 開発計画（tools/pj_manage.py の check・check_dev。記載事項の一覧の key で空きを見る）。
    plan.yaml が無ければ見ない。"""
    import pj_manage
    doc = repo.r("plan.yaml")
    if not isinstance(doc, dict) or not doc:
        return
    where = repo.rp("plan.yaml")
    import kickoff
    ko = kickoff.load(repo.root)
    if ko and not ko.get("_broken"):   # PJ 開始前の取り決めの開発方式を開発の方針の行として見る（PJ 計画書と同じ。tools/kickoff.py）
        doc = {**doc, kickoff.ATTACH: ko}
    res = pj_manage.check(doc, release, pj_manage.load_checklist(repo.root))
    res += pj_manage.check_dev(doc, release, pj_manage.load_dev_checklist(repo.root), pj_manage.infra_environments(repo.root))
    for level, code, msg in res:
        (rep.err if level == "error" else rep.warn)(code, where, msg)


def check_plan_docs(repo: "Repo", rep: Report, release: str | None):
    """Z1・Z2 全体テスト計画と総合テストの観点 / Z3 移行計画 / Z4 品質の目標 / Z5 移行設計（tools/plan_docs.py の check）。
    PJ 計画（plan.yaml）が無い案件（要件定義の前の段）は見ない。原本が無ければ警告。
    移行設計（設計の原本）が無いのは、ほかの設計の原本があるときだけ警告。"""
    import plan_docs
    plan = repo.r("plan.yaml")
    if not isinstance(plan, dict) or not plan:
        return
    data = {k: repo.r(f"{k}.yaml") for k in ("business-requirements", "nonfunctional-requirements", "functional-requirements",
                                             "migration-plan")}
    data["test-plan"] = repo.r("test-plan.yaml")
    data |= {k: repo.d(f"{k}.yaml") for k in ("migration-mapping", "migration-tools", "integration-tests")}
    data["_entities"] = repo.entities
    design_started = any(n != "migration-design.yaml" for n in repo.design)   # 設計の原本がある（基本設計に入った）
    for kind, spec in plan_docs.KINDS.items():
        name = pathlib.PurePosixPath(spec["file"]).name
        design = spec["file"].startswith("docs/02-design/")
        doc = repo.d(name) if design else repo.r(name)
        exists = isinstance(doc, dict) and bool(doc)
        where = repo.dp(name) if design else repo.rp(name)
        for level, code, msg in plan_docs.check(kind, doc, release, plan_docs.load_checklist(repo.root, kind), data, exists=exists,
                                                design_started=design_started):
            (rep.err if level == "error" else rep.warn)(code, where, msg)


def check_infra(repo: "Repo", rep: Report, release: str | None):
    """I1 インフラ方針書（要件の infra-policy.yaml）/ I2 インフラ設計書（設計の infra-design.yaml）/ I3 方針と設計のつながり /
    I4 クラウドの構成図の原本 / I5 構成図と方式設計・技術スタックの食い違い
    （tools/infra_docs.py の check_policy・check_design・check_cloud・check_cloud_refs。オーナー指示 2026-12-20・12-21）。
    方針が無いことは PJ 計画（plan.yaml）がある案件か --release req で、設計が無いことは設計の原本がある案件か --release spec で言う。"""
    import infra_docs
    pol = repo.r(infra_docs.POLICY)
    has_plan = bool(repo.r("plan.yaml"))
    where = repo.rp(infra_docs.POLICY)
    for level, code, msg in infra_docs.check_policy(pol, repo.r("nonfunctional-requirements.yaml"), release,
                                                    infra_docs.load_checklist(repo.root), has_plan=has_plan):
        (rep.err if level == "error" else rep.warn)(code, where, msg)
    for level, code, msg in infra_docs.check_cloud(pol, repo.r("architecture.yaml"), repo.d("tech-stack.yaml"), release):
        (rep.err if level == "error" else rep.warn)(code, where, msg)
    des = repo.d(infra_docs.DESIGN)
    has_design = any(n != infra_docs.DESIGN for n in repo.design)
    where = repo.dp(infra_docs.DESIGN)
    for level, code, msg in infra_docs.check_design(des, pol if isinstance(pol, dict) else None, release, has_design=has_design):
        (rep.err if level == "error" else rep.warn)(code, where, msg)
    for level, code, msg in infra_docs.check_cloud_refs(pol, des):
        (rep.err if level == "error" else rep.warn)(code, where, msg)


def check_tech_fit(repo: "Repo", rep: Report, release: str | None):
    """TF1 設計で確定した技術の組が置き場所で使えない・fit の誤り / TF2 要件の案の同じ物と、止めない知らせ（tools/tech_fit.py の spec_findings）。"""
    import tech_fit
    for level, code, where, msg in tech_fit.spec_findings(repo.root, freeze=release == "spec"):
        rep.add(level, code, where, msg)


def check_wbs(repo: "Repo", rep: Report):
    """W1 詳細な WBS（plan.yaml の wbs）を作れない（フェーズ・タスクが無い・日付の前後が逆）/
    W2 抜けと食い違い（担当・成果物・予定の日付が無い・状況と実績が合わない・schedule と二重・フェーズの期間の外・フェーズの古い名前）/
    W3 Excel のチーム・担当者の呼び名が 8 字を超える（stakeholders.yaml の abbr に短い呼び名を書く）/
    W4 L1〜L5 の名前が長く、Excel の L6 の列を広げた（原本に短い名前 label を書く）/
    W7 成果物の行の文書 ID・章の範囲が目録に無い / W8 作らない文書（廃止・テーラリング）の行と内部管理の文書の客先の作業 /
    W9 作成が終わったのに生成したファイルが無い / W10 章で分けた行が 3 行より多い・要件定義の文書を章の連続した範囲で重ならず全部の章を覆う形に分けていない / W11 分かれる文書の行とファイルが 1 対 1 でない /
    W12 大日程の第 1 階層・全体テスト計画の段がフェーズの原本の複数のフェーズを束ねている・原本の順でない（tools/wbs_phases.py）。
    作業（L6）を既定で展開した後の作業ごとに見る（tools/wbs_sheet.py の check。Excel と同じ展開）。"""
    import wbs_sheet
    doc = repo.r("plan.yaml")
    if not isinstance(doc, dict):
        return
    statuses = None
    lp = repo.root / "docs/lists.yaml"
    if lp.exists():
        try:
            conf = yaml.safe_load(lp.read_text(encoding="utf-8")) or {}
            v = ((conf.get("lists") or {}).get("wbs_status") or {})
            statuses = [str(x) for x in (v.get("values") if isinstance(v, dict) else v) or []] or None
        except yaml.YAMLError:
            statuses = None
    where = repo.rp("plan.yaml")
    for level, code, msg in wbs_sheet.check(doc, statuses):   # 詳細な WBS が無くても、フェーズの古い名前は知らせる（W2。指摘 107）
        (rep.err if level == "error" else rep.warn)(code, where, msg)
    # W12 大日程の第 1 階層・全体テスト計画の段がフェーズの原本の単位で切れているか（tools/wbs_phases.py。オーナー 2026-12-25）
    import wbs_phases
    phs = wbs_phases.load_phases(repo.root)
    for level, code, msg in wbs_phases.check(doc, phs):
        (rep.err if level == "error" else rep.warn)(code, where, msg)
    for level, code, msg in wbs_phases.check_levels(repo.r("test-plan.yaml"), phs):
        (rep.err if level == "error" else rep.warn)(code, repo.rp("test-plan.yaml"), msg)
    for level, code, msg in wbs_phases.check_kinds(repo.root, doc):   # 結合テストのシナリオの行を置くフェーズが無い（独立レビュー F9）
        (rep.err if level == "error" else rep.warn)(code, where, msg)
    if "wbs" not in doc:
        return
    # W3 Excel のチーム・担当者の列に出す呼び名が長い（全角 8 字超。列が広がり線表が右へ押される。2026-12-20 リードの判断 70-l）
    import people
    import render_forms
    keep, keep_names = render_forms.PEOPLE, render_forms.NAMES
    try:
        render_forms.PEOPLE = people.load(repo.root)
        render_forms.NAMES = people.load_names(repo.root)   # W4 の名前は Excel と同じ言い換え（say）で測る
        for raw, shown in wbs_sheet.long_names(doc, render_forms.flat_abbr, render_forms.flat_abbr):
            if people.SH_ID.fullmatch(raw.strip()):
                fix = f"stakeholders.yaml の {raw} に abbr（8 字までの略した呼び名）を書く"
            else:
                fix = "8 字までの名前にする（体制の role か、行の by・person）"
            rep.warn("W3", where, f"WBS の Excel のチーム・担当者に出す呼び名「{shown}」が 8 字を超える（{fix}。元の名前はセルのコメントに出る）")
        # W4 L1〜L5 の名前が右の空いた列に入りきらず、L6 の列を広げた（線表が右へ押される。2026-12-20 リードの判断 70-r）
        catalog = repo.catalog or None
        for sheet, chars, text in wbs_sheet.widened(doc, render_forms.flat_abbr, render_forms.say, render_forms.flat_abbr, catalog):
            rep.warn("W4", where, f"WBS の Excel のシート「{sheet}」は名前が長く、L6 の列を広げた（全角 {chars} 字分）: 「{text}」。"
                                  "短い名前を原本に書く（総合テストの行は観点・要件の label。wbs_plan で行を作り直す）")
    finally:
        render_forms.PEOPLE, render_forms.NAMES = keep, keep_names
    # W7〜W11 成果物の行の文書（目録と、生成したファイル。指摘 138 f）
    for level, code, msg in wbs_sheet.check_docs(doc, repo.catalog or None, repo.root):
        rep.warn(code, where, msg)
    # W5 作業の前後関係（人が書いた after と、原本から導いた先行）・W6 人の行と作った行の重なり（tools/wbs_deps.py。オーナー指摘 110）
    import wbs_deps
    for level, code, msg in wbs_deps.check(doc, repo.root):
        (rep.err if level == "error" else rep.warn)(code, where, msg)


SCREEN_TYPES = req_model.SCREEN_TYPES + tuple(req_model.OLD_TYPES)   # 「一覧」は前の呼び名（検索と一覧として読む）
SCREEN_DEVICES = ("PC", "スマートフォン", "タブレット")


def check_screens(repo: "Repo", rep: Report):
    """V1 想定の画面（functional-requirements の screens）が原本に無い機能・人・業務・遷移先を指す（エラー）/
    V2 人が画面で使う機能がどの画面にも無い・screens が無い（警告）/
    V3 種類「画面」の機能要件が残っている・共通の画面の点検表の画面が無い（警告。オーナー指摘 2026-12-20）/
    V5 画面を持たない機能要件（種類が 外部IF・データ のほか）に no_screen が無い・TBD（警告）/ V6 使う人の足し忘れ（check_screen_users）。"""
    where = repo.rp("functional-requirements.yaml")
    doc = repo.r("functional-requirements.yaml")
    if not isinstance(doc, dict) or not items_of(doc):
        return
    fns = {_s(i.get("id")): i for i in items_of(doc)}
    sh = {_s(i.get("id")) for i in items_of(repo.r("stakeholders.yaml"))}
    br_doc = repo.r("business-requirements.yaml")
    procs = [b for b in ((br_doc or {}).get("processes") or [] if isinstance(br_doc, dict) else []) if isinstance(b, dict)]
    bps = {_s(b.get("id")) for b in procs}
    screens = [x for x in (doc.get("screens") or []) if isinstance(x, dict)] if isinstance(doc.get("screens"), list) else []
    for mv in req_model.screen_kind_moves(doc):   # 画面は画面一覧に一本化した（機能要件の種類「画面」は廃止）
        rep.warn("V3", where, f"機能要件 {mv['fn']}「{mv['name']}」の種類が「画面」。画面は画面一覧（screens）に一本化した。案: {mv['proposal']}")
    if not screens:
        msg = "想定の画面一覧（screens）が無い（システム要件で何がどう作られるかが見えない）"
        rep.warn("V2", where, msg)
        return
    on_screen: set[str] = set()
    seen: set[str] = set()
    for sc in screens:
        sid = _s(sc.get("id")) or "?"
        if sid in seen:
            rep.err("V1", where, f"画面 {sid} が 2 つある")
        seen.add(sid)
        if not _s(sc.get("name")):
            rep.err("V1", where, f"画面 {sid} に名前（name）が無い")
        for f in as_list(sc.get("functions")) + as_list(sc.get("fn")):
            f = _s(f)
            if not f or f == "TBD":
                continue
            if _s(sc.get("status")) != "削除":
                on_screen.add(f)
            if f not in fns:
                rep.err("V1", where, f"画面 {sid} の機能 {f} が機能要件に無い")
        for u in as_list(sc.get("users")):
            u = _s(u)
            if u and u != "TBD" and sh and u not in sh:
                rep.err("V1", where, f"画面 {sid} の使う人 {u} がステークホルダー一覧に無い")
        for b in as_list(sc.get("bp")):
            b = _s(b)
            if b and b != "TBD" and bps and b not in bps:
                rep.err("V1", where, f"画面 {sid} の業務 {b} が業務要件に無い")
        ids = {_s(x.get("id")) for x in screens}
        for t in as_list(sc.get("to")):
            if _s(t) and _s(t) != "TBD" and _s(t) not in ids:
                rep.err("V1", where, f"画面 {sid} の遷移先 {t} が画面一覧に無い")
        if _s(sc.get("type")) and _s(sc.get("type")) not in SCREEN_TYPES:
            rep.warn("V2", where, f"画面 {sid} の種類「{sc.get('type')}」が決まった語（{'・'.join(SCREEN_TYPES)}）に無い")
        for dv in as_list(sc.get("device")):
            if _s(dv) and _s(dv) not in SCREEN_DEVICES and _s(dv) != "TBD":
                rep.warn("V2", where, f"画面 {sid} の端末「{dv}」が決まった語（{'・'.join(SCREEN_DEVICES)}）に無い")
    for fid, it in fns.items():
        kind = _s(it.get("kind"))
        if screen_table.needs_reason(kind) and _s(it.get("status")) != "削除" and fid not in on_screen and not screen_table.filled(it.get("no_screen")):
            rep.warn("V5", where, f"機能要件 {fid}「{_s(it.get('name'))}」（種類 {kind or '未記入'}）はどの画面にも無い。"
                                  "直す場所: 画面で使うなら画面一覧 screens[].functions に足し、画面を持たないなら items[] の no_screen に"
                                  f"代わりの種類（例: 処理のみ）を書く。書くまで、機能の行は対応の表で「{screen_table.NO_SCREEN_WORDS.get(kind, screen_table.UNFILLED)}」と出る")
    need: dict[str, str] = {}
    for bp in procs:
        for st in bp.get("flow") or [] if isinstance(bp.get("flow"), list) else []:
            if isinstance(st, dict) and _s(st.get("means")) == "screen":
                for f in as_list(st.get("fn")):
                    if _s(f):
                        need.setdefault(_s(f), f"{_s(st.get('id'))} の画面の手順")
    for fid, it in fns.items():
        if _s(it.get("kind")) == "画面" and _s(it.get("status")) != "削除":
            need.setdefault(fid, "機能要件の kind が画面")
    missing = [f"{f}（{why}）" for f, why in need.items() if f not in on_screen]
    if missing:
        rep.warn("V2", where, f"人が画面で使う機能がどの画面にも載っていない: {len(missing)} 件（{', '.join(missing[:6])}{' ほか' if len(missing) > 6 else ''}）")
    for x in req_model.rows(doc, "screens_excluded"):
        if not _s(x.get("reason")):
            rep.warn("V3", where, f"共通の画面の除外 {_s(x.get('id')) or '?'} に理由（reason）が無い（理由が無いと点検する）")
    proposed = _proposed_checks(repo)
    for g in req_model.common_screen_gaps(doc, br_doc):
        at = f"（当てはまる業務: {g['where']}）" if g["where"] else ""
        rep.warn("V3", where, f"共通の画面 {g['id']}「{g['name']}」が画面一覧に無い{at}。{g['why']}。足し方: {g['hint']}。"
                              f"要らなければ screens_excluded に id と理由を書く。{_proposal_note(proposed.get(g['id']))}")
    check_common_functions(repo, rep, doc, proposed)
    check_screen_users(repo, rep, where, screens)


# 全員が使う画面（V6）: ログイン・メニューの種類と、名前で分かるもの
EVERYONE_TYPES = ("ログイン・認証", "メニュー")
# 名前の形で見る（「取込エラー一覧」「ヘルプデスクの受付」のような業務の画面は当てない）
EVERYONE_NAMES = re.compile(r"パスワードの?(変更|再設定|再発行)|^(共通の?|システム)?エラー(の?(画面|案内|表示))?$|^(操作の?)?ヘルプ(の?(画面|表示))?$")


def check_screen_users(repo: "Repo", rep: Report, where: str, screens: list[dict]) -> None:
    """V6 使う人の足し忘れ: 全員が使う画面に社内の役割が 1 つか 2 つだけ無い・設計の画面の権限（roles）の役割が要件の使う人に無い（警告）。
    使う人が未定（TBD）の画面は見ない。"""
    import org_layout
    people = {str(i.get("id")): i for i in items_of(repo.r("stakeholders.yaml"))}
    users = {}
    for sc in screens:
        got = [_s(u) for u in as_list(sc.get("users"))]
        if got and all(u in people for u in got):
            users[_s(sc.get("id"))] = got
    inner = [u for u in people if org_layout.side_or_guess(people[u]) not in org_layout.EXT_SIDES and any(u in v for v in users.values())]
    for sc in screens:
        sid, name = _s(sc.get("id")), _s(sc.get("name"))
        if sid not in users or not (_s(sc.get("type")) in EVERYONE_TYPES or EVERYONE_NAMES.search(name)):
            continue
        lack = [u for u in inner if u not in users[sid]]
        if 1 <= len(lack) <= 2 and len(inner) - len(lack) >= 2:
            rep.warn("V6", where, f"全員が使う画面 {sid}「{name}」の使う人に、社内の {'・'.join(lack)} だけが無い。足し忘れなら users に足す"
                                  "（無いままだと、画面と使う人の表で社内の画面に数えられ、表の形が変わる）")
    for sc in items_of(repo.d("screens.yaml")):
        sid = _s(sc.get("id"))
        if sid not in users:
            continue
        if lack := [r for r in (_s(x) for x in as_list(sc.get("roles"))) if r in people and r not in users[sid]]:
            rep.warn("V6", where, f"設計の画面 {sid} の権限（roles）にある {'・'.join(lack)} が、要件の画面の使う人（users）に無い。どちらが正しいかを決めてそろえる")


def _proposed_checks(repo: "Repo") -> dict:
    """点検の項目（CS・CF）ごとに出した提案（問合せ一覧と、採番前の候補の from_check）。"""
    cands = [load_yaml(p, Report()) for p in sorted((repo.root / CANDIDATES).glob("*.yaml"))] if (repo.root / CANDIDATES).is_dir() else []
    return req_model.proposed_checks(repo.r("inquiries.yaml"), *[c for c in cands if isinstance(c, dict)])


def _proposal_note(prop) -> str:
    if not prop:
        return "発注元に確かめるなら `uv run python tools/common_check.py propose` で問合せの候補（種類「提案」）にする"
    done = [i for i, st in prop if naming.sumi(st) in ("回答済", "反映済", "仮置き")]
    ids = "・".join(f"{i}（{st}）" for i, st in prop)
    if done:
        return f"提案 {ids} に回答がある。採用なら原本に足し、不採用なら除外に理由と問合せの ID を書く"
    return f"提案 {ids} の回答を待っている"


def check_common_functions(repo: "Repo", rep: Report, doc: dict, proposed: dict):
    """V4 アプリとして要る機能（templates/checklists/common-functions.yaml）が原本に無い（警告。オーナー指摘 2026-12-20 夕）。"""
    where = repo.rp("functional-requirements.yaml")
    known = {_s(c.get("id")) for c in req_model.load_common_functions()}
    for x in req_model.rows(doc, "functions_excluded"):
        xid = _s(x.get("id"))
        if not _s(x.get("reason")):
            rep.warn("V4", where, f"アプリとして要る機能の除外 {xid or '?'} に理由（reason）が無い（理由が無いと点検する）")
        elif xid not in known:
            rep.warn("V4", where, f"アプリとして要る機能の除外 {xid or '?'} が点検表（common-functions.yaml）に無い")
    extra = [d for d in (repo.r("infra-policy.yaml"),) if isinstance(d, dict) and d]
    for g in req_model.common_function_gaps(doc, repo.r("nonfunctional-requirements.yaml"), extra):
        put = {"機能": "機能要件か画面一覧", "非機能": "非機能要件", "両方": "機能要件か非機能要件"}.get(g["side"], "機能要件")
        rep.warn("V4", where, f"アプリとして要る機能 {g['id']}「{g['name']}」が原本に無い（{g['reason']}）。{g['why']}。"
                              f"要るなら{put}に足す（書き方が点検表の言葉に合わなければ、その行に common: [{g['id']}]）。"
                              f"要らなければ functions_excluded に id と理由を書く。{_proposal_note(proposed.get(g['id']))}")


def field_of(row: dict, path: str):
    cur = row
    for k in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def check_old_states(repo: Repo, rep: Report):
    """L1.旧 案件の台帳・一覧の状態の値と、レビューのフォルダが前の書き方（「〜済み」）。読むのはどちらでもできる（低）。"""
    for rel, n in naming.migrate_sumi(repo.root, write=False):
        rep.warn("L1.旧", rel, f"状態の値が前の書き方（「〜済み」が {n} 件）。`uv run python tools/naming.py migrate-sumi` で「〜済」に書き換える")
    for rel, both in naming.old_folders(repo.root):
        how = "新しい名前のフォルダもあるので、中身を移す" if both else "改名するか、plan.yaml の management.documents.folders に今の名前を書く"
        rep.warn("L1.旧", rel, f"レビューのフォルダが前の既定の名前（今の既定は「{naming.OLD_FOLDER[:-1]}」）。{how}")


def check_lists(repo: Repo, rep: Report):
    """L1 原本の YAML の値が、docs/lists.yaml の一覧に無い。"""
    p = repo.root / "docs/lists.yaml"
    if not p.exists():
        return
    try:
        conf = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        rep.err("L1", "docs/lists.yaml", f"読めない: {e}")
        return
    lists = {}
    for name, v in (conf.get("lists") or {}).items():
        vals = v.get("values") if isinstance(v, dict) else v
        lists[str(name)] = {naming.sumi(x) for x in vals or []}   # 案件の一覧が前の「済み」でも通る
    files: dict[str, list[pathlib.Path]] = {}
    for base in (REQ_DIR, DESIGN_DIR, "docs/00-project", OPS_DIR):
        for f in (repo.root / base).rglob("*.yaml") if (repo.root / base).exists() else []:
            files.setdefault(f.name, []).append(f)
    for c in conf.get("checks") or []:
        if not isinstance(c, dict) or c.get("list") not in lists:
            rep.warn("L1", "docs/lists.yaml", f"checks の一覧の名前が lists に無い: {c}")
            continue
        for f in files.get(str(c.get("file")), []):
            rel = str(f.relative_to(repo.root))
            try:
                doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
            rows = field_of(doc, str(c.get("key", "items"))) if isinstance(doc, dict) else None   # wbs.items のように . でたどる
            rows = rows if isinstance(rows, list) else None
            bad: dict[str, list[str]] = {}
            for row in rows or []:
                if not isinstance(row, dict) or (str(row.get("status") or "") == "削除" and c.get("field") != "status"):
                    continue   # 消した行（ID を使い回さないために残す行）は、選択肢の値を見ない
                v = field_of(row, str(c.get("field")))
                if v in (None, "") or isinstance(v, (list, dict)):
                    continue
                if naming.sumi(v) not in lists[c["list"]]:
                    bad.setdefault(str(v), []).append(str(row.get("id") or row.get("wbs") or row.get("task") or "?"))
            for v, ids in bad.items():
                rep.warn(
                    "L1", rel, f"{c.get('field')} の値「{v}」が一覧 {c['list']} に無い（{', '.join(ids[:5])}"
                               f"{' ほか' if len(ids) > 5 else ''}）。docs/lists.yaml に足すか、値を直す")


def check_forms(repo: Repo, rep: Report):
    """X1 様式のファイル・見出し・シート・列が対応表と合わない（流し込めない章がある）。"""
    for where, msg in render_forms.validate(repo.root, pathlib.Path(__file__).resolve().parent.parent):
        rep.warn("X1", where, msg)


def check_subsystems(repo: "Repo", rep: Report):
    """H1・H2・H3（tools/subsystems.py の check）。"error" のほかは警告（重さは優先度の表）。"""
    names = [*subsystems.ROW_KEYS]
    req = {n: repo.r(n) for n in names}
    paths = {n: repo.rp(n) for n in names}
    br = repo.r("business-requirements.yaml")
    bps = {_s(b.get("id")) for b in (br.get("processes") or [] if isinstance(br, dict) else []) if isinstance(b, dict)}
    for level, code, where, msg in subsystems.check(req, paths, bps):
        if level == "error":
            rep.err(code, where, msg)
        else:   # "warn" は短い名前の長さだけ（重さの低い行）
            rep.warn("H3.短名" if level == "warn" and code == "H3" else code, where, msg)


def check_map_lint(repo: Repo, rep: Report):
    """N7 成果物の関連の図の更新漏れ（tools/map_lint.py）。"""
    import map_lint
    for did, msg in map_lint.findings(repo.catalog or {}):
        rep.err("N7", CATALOG, f"{did}: {msg}")


def _git_out(root: pathlib.Path, *args: str) -> bytes | None:
    try:
        p = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", *args], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def pr_changed(root: pathlib.Path, rel: str) -> tuple[str, dict[str, str | None], list[str]] | None:
    """PR の CI（GITHUB_BASE_REF がある）の、(分かれた所のコミット, 足した・変えた rel の下のファイル → 前の名前（新しい物は None）, 前からあるファイル)。
    名前は root から。PR の外・比べる枝が読めないときは None。"""
    base = os.environ.get("GITHUB_BASE_REF")
    sha = base and (_git_out(root, "merge-base", f"origin/{base}", "HEAD") or b"").decode().strip()
    if not sha:
        return None
    diff = _git_out(root, "diff", "--name-status", "-M", "--relative", "-z", "--diff-filter=d", sha, "HEAD", "--", rel)
    tree = _git_out(root, "ls-tree", "-r", "--name-only", "-z", sha, "--", rel)
    if diff is None or tree is None:
        return None
    fields, changed = iter(diff.decode("utf-8", "replace").split("\0")), {}
    for status in fields:
        if not status:
            break
        old = next(fields)
        new = next(fields) if status[0] in "RC" else old
        changed[new] = None if status[0] == "A" else old
    return sha, changed, [x for x in tree.decode("utf-8", "replace").split("\0") if x]


def _new_words(root: pathlib.Path, where: str, before: tuple) -> list[str]:
    """where の社内の語のうち、分かれた所の同じ文書に無かった物と、数が増えた物。"""
    import customer_words
    sha, changed, tree = before
    old = changed[where]
    names = [old] if old else [x for x in tree if customer_words.doc_key(pathlib.PurePath(x).name) == customer_words.doc_key(pathlib.PurePath(where).name)]
    had: dict[str, int] = {}
    for name in names:
        blob = _git_out(root, "show", f"{sha}:./{name}")
        if blob is None:
            continue
        try:
            counts = customer_words.tally(pathlib.Path(name), root, blob)
        except (ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError):   # 前の版が読めないときは、その版に語は無かったとする
            continue
        for w, n in counts.items():
            had[w] = max(had.get(w, 0), n)
    return sorted(w for w, n in customer_words.tally(root / where, root).items() if n > had.get(w, 0))


def check_customer_words(repo: Repo, rep: Report):
    """N5 客先向けの生成物に社内の語か壊れた文がある（tools/customer_words.py）。"""
    out = repo.root / DP.OUT
    if not out.is_dir():
        return
    import customer_words
    import tailor
    internal = {str(d.get("id")) for d in (repo.catalog or {}).get("documents") or []
                if (tailor.info(d).get("show") == "内部管理" or tailor.internal(d))
                and not (tailor.internal(d) and tailor.published(d))}   # 公開に出す社内向けの文書は語を見る（rev107 の (f)）
    before = pr_changed(repo.root, DP.OUT)   # PR で足した語は、仕様の確定を待たずに止める（前からある分は警告のまま）
    hits = customer_words.scan(out, internal, repo.root)
    if hits and before is None and os.environ.get("GITHUB_BASE_REF") and _git_out(repo.root, "rev-parse", "--is-inside-work-tree") is not None:
        rep.warn("N5", DP.OUT, f"比べる枝 origin/{os.environ['GITHUB_BASE_REF']} が読めないので、今回足した語を分けられなかった（全部を警告にした）")
    import ci_scope
    # 同期の枝は、様式の変わった文書と新しい文書を作るので、前からある語でも「足した」に見える。止めずに知らせる
    # 名前だけでは偽れるので、同期の記録（.harness/lock.yaml）を変えていることも条件にする
    sync = bool(before and os.environ.get("GITHUB_HEAD_REF", "").startswith(ci_scope.SYNC_PREFIX)
                and (_git_out(repo.root, "diff", "--name-only", "--relative", before[0], "HEAD", "--", ".harness/lock.yaml") or b"").strip())
    for rel, words in hits.items():
        where = f"{DP.OUT}/{rel}"
        new = _new_words(repo.root, where, before) if before and where in before[1] else []
        say, why = (rep.warn if sync else rep.err, f"この変更で足した語がある（{'・'.join(new[:8])}）。") if new else (rep.warn, "")
        if rel.rsplit("/", 1)[-1].lstrip("_").startswith(customer_words.OVERVIEW_DOC):
            say("N5", where, f"{why}案件概要に、はじめて参画する人に通じない語がある（{'・'.join(words[:8])}）。"
                             "元の文（決定・改版の記録・課題など）を、文書の名前か中身の言葉に直す")
            continue
        say("N5", where, f"{why}客先向けの文書に社内の語か、番号を消した跡の壊れた文がある（{'・'.join(words[:8])}）。原本の文を、客先の言葉（役割の名前・文書の状態・中身）に直す。この案件で出してよい語は {tailor.FILE} の words の allow に書く")


def run(root: pathlib.Path, release: str | None, build: bool, gate_name: str | None = None,
        features: list[str] | None = None) -> Report:
    rep = Report()
    repo = Repo(root, rep)
    check_flow_cuts(repo, rep)
    check_bool_keys(repo, rep)
    check_refs(repo, rep)
    check_requirements(repo, rep)
    check_inquiry_candidates(repo, rep)
    check_terms(repo, rep, release)
    naming.check(repo, rep)
    check_meta(repo, rep)
    check_decisions(repo, rep)
    check_project(repo, rep)
    check_backrefs(repo, rep)
    check_inquiry_summaries(repo, rep)
    check_forms(repo, rep)
    check_doc_ids(repo, rep)
    check_definition_list(repo, rep)
    check_map_lint(repo, rep)
    check_definitions(repo, rep)
    check_definition_decisions(repo, rep)
    check_customer_words(repo, rep)
    check_figures(repo, rep)
    check_doc_structure(repo, rep)
    check_revisions(repo, rep, release, gate_name)
    check_flows(repo, rep)
    check_overview(repo, rep)
    check_system_flow(repo, rep)
    check_states(repo, rep)
    check_state_figs(repo, rep)
    check_labels(repo, rep)
    check_costs(repo, rep, release)
    check_estimate_basis(repo, rep)
    check_rate_exposure(repo, rep)
    check_master_schedule(repo, rep)
    check_onboarding(repo, rep)
    check_pj_manage(repo, rep, release)
    check_kickoff(repo, rep, release)
    check_plan_review(repo, rep)
    check_plan_docs(repo, rep, release)
    check_infra(repo, rep, release)
    check_tech_fit(repo, rep, release)
    check_wbs(repo, rep)
    check_screens(repo, rep)
    check_subsystems(repo, rep)
    check_data_model(repo, rep, release)
    check_lists(repo, rep)
    check_old_states(repo, rep)
    if release == "req":
        check_release_req(repo, rep)
    if release == "spec":
        check_release_spec_inquiries(repo, rep)
    check_design(repo, rep)
    check_screen_details(repo, rep)
    check_common(repo, rep, build and not release)   # 凍結の検査は、凍結の後に作る物を求めない
    check_interface_details(repo, rep)
    check_design_components(repo, rep)
    check_integration_tests(repo, rep)
    check_function_details(repo, rep)
    check_business_groups(repo, rep)
    legacy.check(repo, rep)
    mig_check.check(repo, rep)
    data_std.check(repo, rep, release)
    data_std.check_refs(repo, rep, release)
    master_values.check(repo, rep)
    check_func_design(repo, rep, release)
    check_operations(repo, rep)
    check_design_trace(repo, rep, release)
    check_function_anchor(repo, rep, release)
    check_design_conflicts(repo, rep, release)
    check_changes(repo, rep, release, gate_name)
    check_gherkin(repo, rep, release)
    check_unit_spec(repo, rep, release)
    check_test_trace(repo, rep, release)
    check_operation_docs(repo, rep)
    check_level_cover(repo, rep, release)
    if build:
        check_unit_tests(repo, rep)
        check_contract_tests(repo, rep)
    check_tailoring(repo, rep)
    check_internal_exposure(repo, rep)
    rep.items = check_levels.grade(rep.items, release, root, gate_name)   # 警告の重さはここで決める
    if features:   # 部分の凍結は、凍結する feature に関わる指摘だけで止める（backlog 153）
        import freeze_scope
        rep.items = freeze_scope.apply(repo, rep.items, features)
    return rep


BASICS = ("Y1", "Y2", "Y3", "G1")   # 途中の段でも残してはいけない: 読めない YAML・番号の重なり・実在しない ID・Gherkin の構文


def run_basics(root: pathlib.Path) -> Report:
    """BASICS のエラーだけを出す。その区分を出す検査だけを回すので速い（hooks の H8 がタスクの完了ごとに使う）。"""
    rep = Report()
    repo = Repo(root, rep)
    if (root / common_scan.CANDIDATES).is_file():   # Repo が読まない原本（check_common が読む）
        load_yaml(root / common_scan.CANDIDATES, rep)
    check_refs(repo, rep)
    check_flows(repo, rep)
    parse_features(repo, rep)
    rep.items = [i for i in rep.errors if i["code"] in BASICS]
    return rep


def _tell_loose_levels(items: list[dict]) -> None:
    """大日程のどのフェーズにも当たらないテストの段を、表の後に 1 行にまとめて出す（表の多くの行に埋もれると、大日程を書く時に気付かない）。"""
    import phase_close
    import stage_report
    names = [i["where"].removeprefix(f"{stage_report.PLAN} ") for i in items if i.get("rule") == "TR3.段"]
    if names:
        print(f"大日程のどのフェーズにも当たらないテストの段 {len(names)} 件: {'・'.join(names)}（{phase_close.PLAN} の、この段が終わるフェーズの行に test_level を書く）")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--release", choices=["req", "spec"])
    ap.add_argument("--features", nargs="+", metavar="名前", help="部分の凍結: --release spec と一緒に使う。凍結する feature"
                                                                "（specs/features からの名前）に関わる指摘だけで止める")
    ap.add_argument("--build", action="store_true", help="テストの側も見る（単体テスト仕様との対応・契約のテストの飛ばしと除外・確定の一覧）")
    ap.add_argument("--basics", action="store_true", help="読めない YAML・番号の重なり・実在しない ID・Gherkin の構文のエラーだけを"
                                                          "速く見る（hooks の H8 と同じ検査）")
    ap.add_argument("--ready", choices=["design"], help="設計チームの入口で、要件定義が一通りできているかを確かめる（tools/req_ready.py）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--gate-name", help="いま確かめているフェーズゲートの名前（req/vN・spec/vN）。このゲートの記録は格上げに数えない")
    ap.add_argument("--record-gate", metavar="NAME", help="--release と一緒に使う。エラーが 0 件なら、残った中の警告を "
                                                          "docs/00-project/gate-log.yaml に NAME のゲートとして記録する")
    a = ap.parse_args()
    if a.record_gate and not a.release:
        ap.error("--record-gate は --release req か spec と一緒に使う")
    if a.features and a.release != "spec":
        ap.error("--features は --release spec と一緒に使う")
    if a.basics and (a.release or a.build or a.ready):
        ap.error("--basics は --release・--build・--ready と一緒に使わない")
    name = a.record_gate or a.gate_name
    if name and a.release and not (check_levels.GATE_NAME_RE.fullmatch(name) and name.startswith(a.release + "/")):
        ap.error(f"ゲートの名前は {a.release}/vN の形にする（{name}）")
    if a.ready:
        import req_ready
        res = req_ready.check(pathlib.Path(a.root))
        print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else req_ready.to_markdown(res))
        return 0 if res["ready"] else 1
    try:
        more = {"features": a.features} if a.features else {}
        rep = run_basics(pathlib.Path(a.root)) if a.basics else run(pathlib.Path(a.root), a.release, a.build, name, **more)
    except ValueError as e:
        ap.error(str(e))
    if a.record_gate:   # いま記録するので「記録がまだ無い」は言わない
        rep.items = [i for i in rep.items if i["code"] != "C6"]
    if a.json:
        print(json.dumps({"errors": rep.errors, "warnings": rep.warnings, "infos": rep.infos}, ensure_ascii=False))
    else:
        if text := master_values.notice(rep.items):      # 表は何百行にもなるので、人が見る物を先に出す
            print(text)
        if rep.items:
            order = {"error": 0, "warn": 1, "info": 2}
            label = {"error": "エラー", "warn": "警告", "info": "情報"}
            print("| 重さ | 検査 | 優先度 | 場所 | 中身 |\n|---|---|---|---|---|")
            for i in sorted(rep.items, key=lambda x: (order[x["level"]], x["code"])):
                msg = i["msg"].replace("|", "\\|")   # 表の中の縦棒は逃がす（直し方の文は中身を変えない）
                print(f"| {label[i['level']]} | {i.get('rule') or i['code']} | {i.get('priority') or '—'} | {i['where']} | {msg} |")
            print()
        _tell_loose_levels(rep.items)
        print(f"spec-check: エラー {len(rep.errors)} 件 / 警告 {len(rep.warnings)} 件 / 情報 {len(rep.infos)} 件")
    if a.record_gate and not rep.errors:
        print(check_levels.record_gate(pathlib.Path(a.root), a.release, a.record_gate, rep.items), file=sys.stderr)
    return 1 if rep.errors else 0


# 「データ移行は無し」と決めた文。否定が「データ移行」か「移行するデータ」に直に付く形だけを読む
# （「データ移行に問題はない」「データ移行の漏れが無いよう」は読まない）
_NONE = (r"(?:無し|なし|無い|ない|無(?=[。、，,）)\s]|$)|ありません|不要|対象外|しない|しません|せず|行わない|行わず|行いません"
         r"|実施しない|実施せず|実施しません|発生しない|発生せず|発生しません)"
         # 条件の文（「移行しないと業務が止まる」「移行がないと困る」「無い場合は」）は読まない。「ないと決めた」の引用は読む
         r"(?!場合|なら|ときは|と(?!決|す|し|整理|判断|合意|確定|確認|いう|考え))")
NO_DATA_MIGRATION = re.compile(
    rf"データ(?:の)?移行(?:の対象|対象|の作業|作業)?(?:は|も|を|が|[:：])?[、 　]*{_NONE}"      # データ移行は無し・データ移行の対象は無い
    rf"|(?:移行する|移行対象の|移行の対象となる|移行)データ(?:は|も|が)?[、 　]*{_NONE}"      # 移行するデータは無い
    rf"|データ(?:は|も|を)[、 　]*(?:移行(?:しない|しません|せず)|移さ(?:ない|ず)|移しません)")   # データは移行しない


def check_project(repo: "Repo", rep: Report):
    """Q1 project_type が standard・migration でない / Q2 scopes（まとまりごとの種別）の形と project_type との食い違い /
    Q3 data_migration が有・無でない、無なのに決定の記録（DC）にデータ移行の理由が無い（tools/case_type.py。PJ 管理）。"""
    import case_type as CT
    pr = repo.project
    if not isinstance(pr, dict):
        return
    where = "project.yaml"
    raw = pr.get("project_type")
    ptype = CT.project_type(pr)
    if "project_type" in pr and not _s(raw):
        rep.warn("Q1.未定", where, "project_type が未定のまま（standard か migration を人が決めて書く）")
    elif "project_type" in pr and ptype not in CT.TYPES and not str(raw or "").startswith("{{"):
        rep.warn("Q1", where, f"project_type が「{raw}」（standard か migration。混在は migration にして scopes を書く）")
    sc = pr.get("scopes")
    if sc not in (None, "", []) and not isinstance(sc, list):
        rep.warn("Q2", where, "scopes が並びでない（[{area, type, method, data_migration, basis}] の形にする）")
    types = set()
    for i, x in enumerate(sc if isinstance(sc, list) else [], 1):
        if not isinstance(x, dict):
            rep.warn("Q2", where, f"scopes の {i} 件目が項目の形でない")
            continue
        head = f"scopes の {i} 件目（{_s(x.get('area')) or '名前なし'}）"
        if not _s(x.get("area")):
            rep.warn("Q2", where, f"{head}に area（まとまりの名前）が無い")
        t = _s(x.get("type"))
        types.add(t)
        if t not in CT.SCOPE_TYPES:
            rep.warn("Q2", where, f"{head}の type が「{t}」（{'・'.join(CT.SCOPE_TYPES)}）")
        if _s(x.get("method")) and _s(x.get("method")) not in CT.METHODS:
            rep.warn("Q2", where, f"{head}の method が「{_s(x.get('method'))}」（{'・'.join(CT.METHODS)}）")
        if x.get("data_migration") is not None and _s(x.get("data_migration")) not in CT.DATA_MIGRATION:
            rep.warn("Q2", where, f"{head}の data_migration が「{_s(x.get('data_migration'))}」（{'・'.join(CT.DATA_MIGRATION)}）")
        basis = [_s(b) for b in as_list(x.get("basis")) if _s(b)]
        if not basis:
            rep.warn("Q2.根拠", where, f"{head}に basis（根拠の RFP の ID）が無い")
        elif "rfp-items.yaml" in repo.req:
            gone = [b for b in basis if not repo.exists(b)]
            if gone:
                rep.warn("Q2", where, f"{head}の basis {'・'.join(gone)} が RFP の項目に無い")
    if ptype == "standard" and "マイグレ" in types:
        rep.warn("Q2", where, "project_type は standard なのに、scopes にマイグレのまとまりがある（migration にする）")
    if ptype == "migration" and types and "マイグレ" not in types:
        rep.warn("Q2", where, "project_type は migration なのに、scopes にマイグレのまとまりが無い（standard にする）")
    dm = pr.get("data_migration")
    if dm is not None and _s(dm) not in CT.DATA_MIGRATION:
        rep.warn("Q3", where, f"data_migration が「{dm}」（{'・'.join(CT.DATA_MIGRATION)}。書かなければ有）")
        return
    if CT.data_migration(pr) != "無":
        return
    if any(_s(x.get("data_migration")) == "有" for x in CT.scopes(pr)):
        rep.warn("Q3", where, "data_migration は無なのに、scopes にデータ移行が有のまとまりがある")
    plan = repo.r("migration-plan.yaml")
    rows = plan.get("data") if isinstance(plan, dict) else None
    groups = [_s(x.get("id") or x.get("name")) or "名前なし" for x in rows if isinstance(x, dict)] if isinstance(rows, list) else []
    if groups:
        rep.warn("Q3", repo.rp("migration-plan.yaml"), f"data_migration は無なのに、移行計画にデータのまとまりがある（{'・'.join(groups[:5])}"
                 f"{f' ほか {len(groups) - 5} 件' if len(groups) > 5 else ''}）。data_migration を有にするか、行を消す")
    gone = {str(i) for d in items_of(repo.decisions) for i in as_list(d.get("supersedes"))}
    if not any(NO_DATA_MIGRATION.search(str(d.get(k) or "")) for d in items_of(repo.decisions) if str(d.get("id")) not in gone
               for k in ("decision", "reason")):
        rep.warn("Q3.理由", where, "data_migration を無にした理由が決定の記録（DC）に無い（「データ移行は無し。…のため」の決定を足す）")


def check_operation_docs(repo: "Repo", rep: Report):
    """TR テスト結果報告書（tools/stage_report.py）・OM 運用保守の原本（tools/ops_docs.py）・DU 文書を書く時期（tools/doc_due.py）。"""
    import doc_due
    import ops_docs
    import stage_report
    cat = repo.catalog or {}
    for source, look in ((stage_report.FILE, lambda: stage_report.check(repo.root) + stage_report.check_plan(repo.root)), (OPS_DIR, lambda: ops_docs.check(repo.root, cat)),
                         (doc_due.PHASES, lambda: doc_due.check(repo.root, cat))):
        try:
            found = look()
        except yaml.YAMLError as e:   # 誤りの文は原本の行を含むので出さない（鍵の値が混じりうる）
            m = getattr(e, "problem_mark", None)
            found = [("error", "Y1", source, f"YAML を読めず、検査できない（{f'{m.line + 1} 行目の近く' if m else '場所は不明'}）")]
        for level, code, where, msg in found:
            rep.add(level, code, where, msg)


def check_tailoring(repo: "Repo", rep: Report):
    """Q4 テーラリング（docs/00-project/tailoring.yaml）の形と理由（tools/tailor.py の check）。
    Pages に出さない客先向けの文書（名前が _ で始まる）は、check_rate_exposure が飛ばすので、ここで単金（K5）を見る。"""
    import estimate
    import tailor
    for level, code, msg in tailor.check(repo.root, repo.catalog or {}):
        (rep.err if level == "error" else rep.warn)(code, tailor.FILE, msg)
    drop_excluded(repo, rep)
    out = repo.root / DP.OUT
    hidden = [str(d.get("id")) for d in (repo.catalog or {}).get("documents") or []
              if isinstance(d, dict) and not tailor.published(d) and not tailor.internal(d)]
    if not (hidden and out.is_dir()):
        return
    doc = repo.r("estimate.yaml")
    est = doc if isinstance(doc, dict) else {}
    values = estimate.public_values(est)   # check_rate_exposure と同じ判定
    for p in sorted(x for did in hidden for x in out.rglob(f"_{did}_*") if x.suffix in (".html", ".pptx", ".docx", ".xlsx")):
        hits = estimate.rate_hits(_out_text(p), values)
        if hits:
            rep.err("K5", f"{DP.OUT}/{p.relative_to(out).as_posix()}",
                    f"客先向けの文書に単金が出ている（{'・'.join(list(dict.fromkeys(hits))[:4])}）。原本の文を直して作り直す")


# 文書を作らないと決めたときに外す、その文書の原本の欠けと中身の空きの番号
MADE_BY = {"DOC-T01": ("Z1", "Z4"), "DOC-T02": ("Z2",), "DOC-P03": ("Z3",), "DOC-D04": ("Z5",), "DOC-I01": ("I1",), "DOC-I02": ("I2",)}


def drop_excluded(repo: "Repo", rep: Report):
    """テーラリングで作らない（作成しない・ほかで代える）文書の警告を外す（在る原本の誤り＝エラーは残す）。"""
    import tailor
    gone = {str(d.get("id")) for d in (repo.catalog or {}).get("documents") or [] if isinstance(d, dict) and tailor.excluded(d)}
    codes = {c for did, cs in MADE_BY.items() if did in gone for c in cs}
    if codes:
        rep.items = [i for i in rep.items if not (i["level"] == "warn" and i["code"].split(".")[0] in codes)]


def _plain(s: str) -> str:
    """文の突き合わせ用: 文字参照を戻し、空白と改行（文節の改行を含む）を除く。"""
    return re.sub(r"[\s\u200b]+", "", html.unescape(s))


# Q5 の問いの比べ方（backlog 158）。長い問いは句読点・空白・全角半角・語尾をそろえて先頭 16 字、短い問いは句読点も残して全文。
# 画像の中の文は読めない（対象外）。
_PROBE_LEN, _LONG_LEN, _LOOSE_MIN, _STRICT_MIN = 16, 40, 8, 5
_ID_IN_Q = id_shapes.PAREN_ID_RE
_WORD = re.compile(r"[ァ-ヴー]{4,}|[一-龠々]{4,}|[A-Za-z][A-Za-z0-9_]{3,}")   # 固有の語の形（4 字以上。短い語は一般の語が多い）
_SOURCE_DIRS = ("docs", "specs", "templates", "tools", "db")
_SOURCE_SUFFIX = {".yaml", ".yml", ".md", ".py", ".feature", ".sql", ".json", ".txt", ".csv", ".j2", ".html"}
_NOT_PUBLIC = {"inquiries.yaml", "gate-log.yaml", "check-waivers.yaml"}   # 問合せの原本と控え・指摘の写し（内部の語が入る）


def _width(s) -> str:
    """文字参照を戻し、全角半角をそろえて、空白と改行を除く。"""
    return unicodedata.normalize("NFKC", _plain(str(s or "")))


def _loose(s) -> str:
    """長い問いの比べ方: 句読点と記号も除き、語尾（ですか・でしょうか・ますか）をそろえる。"""
    text = re.sub(r"[\W_]+", "", _width(s))
    return re.sub(r"ます(?:でしょう)?か", "ます", re.sub(r"の?(?:でしょうか|ですか)", "", text))


def _strict(s) -> str:
    """短い問いの比べ方: 句読点は残す（語だけの一致で止めない）。"""
    return _width(s).replace("でしょうか", "ですか")


def _public_text(repo: "Repo", client: list[dict]) -> str:
    """客先に出てよい言葉: 内部でない問合せの行と、問合せの原本・候補の控え・ゲートの記録を除く原本とテンプレートと道具。"""
    parts = [v for r in client for _, v in walk(r)]
    files = [repo.root / "project.yaml"] + [f for d in _SOURCE_DIRS for f in sorted((repo.root / d).rglob("*"))]
    for f in files:
        if f.is_file() and f.suffix in _SOURCE_SUFFIX and f.name not in _NOT_PUBLIC and "candidates" not in f.relative_to(repo.root).parts:
            parts.append(f.read_text(encoding="utf-8", errors="ignore"))
    return " ".join(parts)


def _probe(question, asked: list[str], wording: str, public: str) -> "tuple[str, re.Pattern] | None":
    """問いの文から、生成物を探す手がかり（比べ方と正規表現）。ID は呼び名に言い換えて出るので、長い問いは ID で区切った一番長い
    部分の先頭 16 字を見て、それが公開の言葉（wording。_loose 済み）にあれば先頭 40 字にする。顧客の問合せ（asked。_loose 済み）と
    その長さでも区別できない・短すぎる・公開の言葉（public。_strict 済み）にある短い問いは None（ID の有無だけを見る）。"""
    parts = _ID_IN_Q.split(str(question or ""))
    best = max((_loose(x) for x in parts), key=len, default="")
    if len(best) >= _LOOSE_MIN:
        head = best[:_PROBE_LEN]
        if head not in wording:   # 業務の言い方と同じ書き出しは、漏れの手がかりにならない
            return "loose", re.compile(re.escape(head))
        head = best[:_LONG_LEN]     # 原本に写した問いは公開の言葉に入るので、長く続く一致は公開の言葉にあっても止める
        return None if any(head in q for q in asked) else ("loose", re.compile(re.escape(head)))
    texts = [_strict(x) for x in parts]
    if sum(map(len, texts)) < _STRICT_MIN:
        return None
    rx = re.compile(".{0,40}?".join(map(re.escape, texts)))   # ID の所は呼び名でもよい
    return None if rx.search(public) else ("strict", rx)


def _internal_words(rows: list[dict], public: str) -> list[str]:
    """内部の問合せ（問い・案・理由・回答）にだけある語。"""
    texts = []
    for r in rows:
        answer = r.get("answer")
        texts += [r.get("question"), r.get("proposal"), r.get("reason"), r.get("alternatives"),
                  answer.get("text") if isinstance(answer, dict) else answer]
    text = _ID_IN_Q.sub(" ", unicodedata.normalize("NFKC", " ".join(str(t) for t in texts if t)))
    known = _width(public)
    return sorted({w for w in _WORD.findall(text) if w not in known}, key=lambda w: (-len(w), w))


def check_internal_exposure(repo: "Repo", rep: Report):
    """Q5 内部で答える問合せ（answer_by: 内部）が客先向けの成果物に出ている。deliverables/ の生成物のうち、名前が _ で始まる
    社内用のファイルとフォルダを除いたもの（Pages に出るもの）に、内部の問いの文・内部の問合せの ID・「内部回答」のシートがあればエラー。
    Q5.語 内部の問合せにだけある語が出ていれば警告（言い換えた文の手がかり）。画像の中の文は見ない。"""
    import inquiries as INQ
    out = repo.root / DP.OUT
    all_rows = items_of(repo.r("inquiries.yaml"))
    rows = [r for r in all_rows if r.get("answer_by") == "内部"]
    if not (rows and out.is_dir()):
        return
    client = [r for r in all_rows if r.get("answer_by") != "内部"]
    public = _public_text(repo, client)
    asked, wording, strict = [_loose(r.get("question")) for r in client], _loose(public), _strict(public)
    probes = {str(r.get("id")): _probe(r.get("question"), asked, wording, strict) for r in rows}
    words = _internal_words(rows, public)
    numbers = INQ.numbers_of(rows)
    for p in sorted(out.rglob("*")):
        rel = p.relative_to(out)
        if p.suffix not in (".html", ".pptx", ".docx", ".xlsx") or any(x.startswith(("_", "~$")) for x in rel.parts):
            continue
        raw = _out_text(p)
        text = {"loose": _loose(raw), "strict": _strict(raw)}
        plain = _width(raw)
        if p.suffix == ".html":   # ID は属性（リンクの説明）にも入る
            raw = p.read_text(encoding="utf-8", errors="ignore")
        hits = [i for i, q in probes.items() if q and q[1].search(text[q[0]])]
        hits += [i for i in INQ.mentions(raw, numbers) if i not in hits]
        if p.suffix == ".xlsx":
            try:
                with zipfile.ZipFile(p) as z:
                    if 'name="内部回答"' in z.read("xl/workbook.xml").decode("utf-8", "ignore"):
                        hits = hits or ["「内部回答」のシート"]
            except (zipfile.BadZipFile, OSError, KeyError):
                pass
        where = f"{DP.OUT}/{rel.as_posix()}"
        if hits:
            rep.err("Q5", where, f"内部で答える問合せが客先向けの成果物に出ている（{'・'.join(hits[:4])}）。render.py で作り直し、手で直した成果物は直す")
        elif found := [w for w in words if w in plain]:
            rep.warn("Q5.語", where, f"内部の問合せにだけある語が客先向けの成果物に出ている（{'・'.join(found[:4])}）。"
                                    "内部の検討の中身が出ていないかを確かめる")


if __name__ == "__main__":
    sys.exit(main())
