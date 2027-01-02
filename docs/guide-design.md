# 設計チーム

<p class="lead">要件定義の原本から、設計書とテストの仕様を作るチームである。人が読む設計書と、AI が実装に使う設計書の両方ができる。</p>

- **始め方**: 要件定義の PR をマージした後に、「進めて」と打つ。
- **承認するのは人**: 承認すると仕様書が凍結される（実装が読む版が決まる）。凍結するまで、実装は始まらない。
- **2 回目からは一部だけ**: 回答や議事録が来たら、影響のある設計だけを直す。

## 場面から探す

| 今の場面 | 打つ物 | 終わると |
|---|---|---|
| [設計を始めて、承認する](./runbook.md#s-設計を承認して-仕様書を凍結する)（実行手順書） | 「進めて」 | 仕様書が凍結され、実装を始められる |
| [回答・議事録を受けて直す](#s-2-回目以降-改訂) | `/pj --mode 改訂` | 影響のある設計だけが直る |
| [テストの抜けを確かめる](#s-テストの抜けを確かめる) | `uv run python tools/test_trace.py --gaps` | どのテストでも確かめない要件が分かる |
| [選んだ技術が置き場所で動くかを確かめる](#s-技術が置き場所で動くかを確かめる) | `uv run python tools/tech_fit.py check` | 使えない組・条件のある組・まだ確かめていない組が分かる |
| [同梱の組み合わせ（裏側が Python、画面が React）と違う技術で作る](./guide-stack.md#s-全体の順)（ほかの技術で作るとき） | `/design-team` | 作り始める前に足す物と、承認の順が決まる |
| [機能ごとに守ることを決める](#s-機能ごとの守る原則を決める) | `/pj --until design --mode 改訂` | 設計と実装で迷ったときに戻る所ができる |
| [設計書の見た目や文を直す](./runbook.md#s-レビューの指摘を受けて-成果物を直す)（実行手順書） | `/doc-talk DOC-D01` | 直した文書の PR が出る |
| [合意した後の変更を受ける（追加開発）](#s-追加開発-合意した後の変更の要求) | Actions の「変更の承認」 | 変更 1 件の前と後・影響・承認・反映した版が、番号 1 つでたどれる |

<span id="s-このチームでできること"></span><span id="s-担当者の早見表"></span>`/` で始まる物と「進めて」は Claude Code に、`uv run` で始まる物はターミナルに打つ。どちらも案件のリポジトリで打つ。

## チームの構成図

段ごとに設計を書き、要件からの抜けと、実装できる細かさかを別の担当が確かめる。最後に人が承認する。

<p class="fig"><a href="./img/team-design.svg"><img src="./img/team-design.svg" alt="設計チームが、要件の原本から段ごとに設計を書き、点検とレビューを通して、人の承認で凍結する流れの図" style="width:100%;height:auto"></a></p>

図をクリックすると原寸で開く。

## 人が決めること

<span id="s-PM-が見る要点"></span>

| 決めること | いつ | 気をつけること |
|---|---|---|
| WBS の行の日付と担当 | 設計を始めるとき | 仮の行は案件リードが作る。設計の終わりに、設計に合わせて置き換わる |
| 点が 0.85 に届かなかった観点を、残してよいか | 設計の PR | 理由は PR の先頭に書いてある |
| 設計で決まらなかったこと | 設計の PR | 客先に聞くなら、問合せにする |
| 凍結の範囲 | 承認の前 | 全部でも、機能のまとまり（feature）ごとでもよい |
| 機能ごとに守る原則 | 任意 | 担当が案を出し、人が選ぶ |
| 追加開発の変更の承認 | 日程と費用を合意したとき | Actions の「変更の承認」（`change-approve`）を、受託側と発注元で 1 回ずつ |

## 段と担当

<span id="s-設計"></span>

設計チームは、要件定義の原本をそのまま読む。始めに、原本がそろっているかを道具で確かめ、足りなければ止まる。粗い所は推して埋めず、要件定義に戻す。

| 段 | 担当 | 作る物 |
|---|---|---|
| 1 方式と技術 | `system-architect`・`infra-planner` | 方式・使う技術と版・インフラ設計 |
| 2 データと構造 | `data-architect`・`module-designer`・`interface-designer` | データの項目・モジュール・外部とのつなぎ・API |
| 3 機能と画面 | `function-designer`・`ux-designer` | 機能・決定表・画面 |
| 4 仕様とテスト | `spec-writer`・`test-designer` → `spec-challenger` | 受け入れのシナリオ・単体から総合までのテスト。最後の担当が抜けを探す |
| 5 図解 | `doc-visualizer` | 章ごとの図と、人が読む文書 |
| 6 抜けの点検 | `spec-challenger` | 要件ごとに、当たる設計があるか |
| 7 実装できるかの点検 | `spec-challenger` | 機能ごとに、実装に要る決めがそろっているか |
| レビュー | `design-reviewer` | 観点ごとの点と指摘 |

段 3 では、先に `ux-designer` 1 人が画面の型ごとに 1 本を書く。共通の部品を決めてから、残りを並べて書く。点検で見つかった抜けは、その段の担当が直す。

書いてよい場所と止められる操作は、どのチームも同じである（[hooks の一覧](./guide-ops.md#s-hooks-の一覧)）。技術の選び方は[ハーネスの設計](./harness-design.md#s-7-技術選定の段)にある。

<span id="s-入口のコマンド"></span>
<details class="note" markdown="1">
<summary>補足: 設計チームだけを直に呼ぶとき</summary>

```claude 案件のリポジトリ
/design-team --mode 初回 --limit 180
```

WBS の仮の行は作られない。ふだんは「進めて」を使う。

</details>

## 検査

| 何を確かめるか | 道具・担当 | 通る条件 |
|---|---|---|
| 要件定義がそろったか | `spec_check.py --ready design` | 足りない物が 0 件。残したまま進めるのは、オーナーが決めたときだけ |
| 要件からの抜け | `design_trace.py --gaps` | 当たる設計の無い要件が 0 件 |
| 実装できる細かさか | `design_trace.py --impl` | 決めの足りない機能が 0 件 |
| テストの抜け | `test_trace.py --gaps` | テストの無い要件・設計が 0 件 |
| 技術が置き場所で動くか | `tech_fit.py check` | 使えない組が 0 件（使うと決めた組は、決定の記録がある） |
| 設計の中身 | `design-reviewer` | 観点ごとに 0.85 以上。観点は、データ・セキュリティ・テストのしやすさ・図と詳細・技術と非機能・画面の揃い |
| 承認してよいか | `spec_check.py --release spec` | エラーが 0 件 |

検査の記号の意味は[困ったとき](./guide-ops.md#s-困ったとき)で引く。

## 仕様書の承認と凍結

打つ順は[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)にある。ここでは、凍結の決まりだけを書く。設計の担当、PM と業務の担当が承認したら、凍結を動かす。

| 決まり | 内容 |
|---|---|
| 承認する人 | 設計の担当・PM・業務の担当。検査に通っただけでは、承認ではない |
| 版の名前 | `spec/v1`・`spec/v2` と増える。タグは Actions の `spec-release` だけが打つ |
| 一部だけの凍結 | feature の名前を並べる。前の版で凍結した feature は、次の版にも入る |
| 一部だけのときの検査 | 凍結する feature に関わる指摘だけで止まる。ほかの feature と WBS・見積の指摘は、警告になる |
| 実装が読む版 | 自分の feature が入っている版だけ。無ければ、実装は始まらない |
| 残りを凍結するとき | `features` を付けずに `spec-release` を動かすと、全部が入る |

設計と実装を重ねる日程なら、できた feature から先に凍結する。

| 困ったとき | すること |
|---|---|
| 「影響の要確認の組が … 件残っている」（OB5）と出た | [改訂](#s-2-回目以降-改訂)の 3 と 4 で、残りを確かめる |
| 「クラウドの構成図の原本 … が無い」（I4）と出た | 直すのは要件定義のインフラの担当である。「`infra-planner` に、クラウドの構成図の原本を書かせて」と頼む |
| 警告を直さずに凍結したい・承認の記録が PR に無い | [実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)の「困ったとき」で引く |

## 手順

### テストの抜けを確かめる

<p class="scene" markdown="1">場面: 要件と設計が、どのテストで確かめられるかを見たい。</p>

**1. 足りない行を出す**

```bash 案件のリポジトリ
uv run python tools/test_trace.py --gaps
```

起きること: テストの無い要件と設計が、1 行ずつ出る。

**2. 道具が見ない所を読む**

点検表（`templates/checklists/test-design.yaml`）のうち、組み合わせの抜け・画面の表示の期待・後片付け・期待値の承認は、人が読む。

| ほかに見たい物 | 付ける物 |
|---|---|
| 全部の対象と、当たるテスト | 何も付けない |
| 検査の指摘だけ | `--check` |
| 回答を待っているテスト | `--pending` |

記号（TC1〜TC6）の意味は[成果物の形](./deliverable-specs.md#s-テストの点検)にある。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 技術が置き場所で動くかを確かめる

<p class="scene" markdown="1">場面: 提案や設計で選んだ言語・フレームワーク・DB が、選んだ置き場所（ローカル・AWS・Vercel・Neon など）で動くかを、作る前に知りたい。</p>

**1. RFP に技術か置き場所の指定があれば、RFP を照らす**

```bash 案件のリポジトリ
uv run python tools/tech_fit.py rfp <RFP のファイル>
```

起きること: RFP に出る技術と置き場所の名前を読み、組ごとの結果と、読んだ行が出る。名前を読むだけなので、「使わない」と書いた文も拾う。ここでは何も止めない。読めるのは文字のファイル（`.md`・`.txt`）だけである。

**2. 技術スタックの原本に、照らす値（`fit`）を書く**

```bash 案件のリポジトリ
uv run python tools/tech_fit.py draft
```

起きること: 設計の原本があれば設計の、無ければ要件の案の `tech-stack.yaml` を読み、`fit` の無い行の下書きと、読めなかった語が出る。原本は書き換えない。下書きは文から名前を読んだだけなので、`choice` と見比べてから行に書く。

```yaml
fit_required: true                     # 新しい案件の原本には、要件の案と設計の両方に初めから入っている
items:
  - {id: TS-01, layer: API, choice: Spring Boot 4.2（Java 21）, fit: {tech: [spring-boot@4.2, java@21], at: [aws-ecs]}}
  - {id: TS-02, layer: 認証, choice: 社内の認証の仕組み, fit: {none: 認証の仕組み}}
```

版は 1 つに決めて、`番号@版` の形で書く。番号は `templates/standards/tech-fit.yaml` にある。

**3. 照らす**

```bash 案件のリポジトリ
uv run python tools/tech_fit.py check
```

起きること: `fit` の値だけを対応の表と照らす。止める・通すは、`choice` の文では決まらない。

| 結果 | 意味 | すること |
|---|---|---|
| 使える | 公式の頁に根拠がある | 無し |
| 条件つき | ベータ・コンテナで出す・期限が近い・頁に版の条件が無く、版を照らせない、など | 条件を受け入れるかを決める |
| 使えない | 公式の頁では動かない | 技術か置き場所を変える。設計の凍結は、ここで止まる |
| 未確認 | 対応の表に無いか、確かめた日から 90 日を過ぎた | 4 で確かめる。「使える」と数えない。止まらないが、凍結の検査に件数と名前が出る |

**4. 未確認の組を確かめて、案件の表に足す**

道具が出す公式の頁を読み、`docs/00-project/tech-fit.yaml` に書いて、3 をもう一度打つ。

```yaml
rows:
  - tech: ruby
    at: aws-lambda
    state: 使える
    versions: {"4.0": 2029-03-31}      # 版: サポートの終わり。頁に無ければ null
    checked: 2027-01-02                # 頁を読んだ日
    evidence:
      - url: https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtimes.md
        quote: "| Ruby 4.0 | `ruby4.0` | Amazon Linux 2023 | Mar 31, 2029 |"   # 頁の文の写し
```

<div class="check" markdown="1">

- 条件つきの条件を、発注元か設計の担当が知っているか
- 「照らした組 … 件」の数が、思った数と合うか。0 件なら何も照らしていない
- 「行ごとの扱い」を 1 行ずつ見て、文と、書いた番号・版が合うか。使う技術を「照らさない」にしていないか（凍結の検査にも同じ一覧が出る）

</div>

| 困ったとき | すること |
|---|---|
| 部品ごとに置き場所が違い、実際には組まない組で止まった | 行の `fit` に `at` を足す（`fit: {tech: [java@21], at: [aws-ecs]}`）。その技術は、そこだけと照らす |
| 表に無い技術か置き場所を使う | `fit: {tech: [other], name: COBOL 2014}`（置き場所は `place: [other]`）と書く。結果は未確認になる |
| 前の版から来た案件で「fit の無い行 … 件」と出る | 止まらない。照らすときは全部の行に `fit` を書き、要件の案と設計の原本の先頭に `fit_required: true` を足す。以後は、書き忘れた行が凍結で止まる。やめるときは両方を `false` にし、`fit_off` に理由と承認した人の名前を書く |
| 「使えない」（TF1）で凍結できないが、使うと決めた | 決定の記録を起こし、行に `fit: {tech: [sqlite], at: [vercel], accept: [{tech: sqlite, at: vercel, decision: DC-012}]}` の形で番号を書く |
| 公式の頁が変わり、表の「使えない」がもう正しくない | 案件の表に行を書き、`decision` に決定の番号を足す。番号が無いと、表の誤りとして止まる。公式の頁のホストが標準の表に出てこなければ、`hosts` にも書く |
| 設計の段で、どの言語も「条件つき」になる | 「適合の試しの合格の記録がまだ無い」だけなら、公式の頁では使える。守りがその技術で効くかの試しの記録が無い間は、使えると数えない |
| 表が古い・「使った行のうち … 件が」で始まる知らせが出た（未確認に落ちる 30 日前から出る） | `uv run python tools/tech_fit.py recheck` を打つ（公式の頁へつなぐ）。引用した文が消えた行と頁の日付が変わった行は、頁を読んで直す。出なかった行は `checked` を今日の日付に直す。「読めなかった」と出た行は、変わったかが分からないので、後でもう一度打つ。標準の表は汎用版の側が週 1 回見直して直し、案件は同期で受け取る |

見ていない物: `choice` に書いたが `fit` に書き忘れた、表に無い名前・使用許諾・アプリの大きさと実行時間（置き場所の上限を出すだけで、比べない）・言語から AWS の DB へつなぐ部品・地域とデータの持ち出し。

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

### 機能ごとの守る原則を決める

<p class="scene" markdown="1">場面: 詳細設計や実装で迷ったときに戻る所を、機能ごとに決めておきたい。使わない案件では、何も変わらない。</p>

**1. `project.yaml` の `anchor_businesses` に、業務の名前を書く**

例: `[受注]`。1 つの業務から始める。直したら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

**2. 案を作らせる**

```claude 案件のリポジトリ
/pj --until design --mode 改訂
```

起きること: 機能ごとに、守る原則の案（5 つまで）と根拠が出る。

**3. 基本設計書の「機能要件」のシートで案を読み、選ぶ**

PR は、まだマージしない。原則は、PR の枝の `functional-requirements.yaml` で直す。残す原則は `status` を `採用` にする。選ばない案は行を消し、番号と理由を `principles_retired` に書く。

**4. 直した中身を、同じ PR に足す**

```bash 案件のリポジトリ（PR のブランチ）
uv run python tools/render.py
git add docs deliverables .harness/made-files.txt
git commit -m "docs: 守る原則を選ぶ"
git push origin HEAD
```

**5. 原則の文を変えたら、2 をもう一度打つ**

起きること: その原則に関わる設計とテストを、担当が確かめ直す。

**6. 承認の検査と記録をしてから、PR をマージして凍結する**

[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)の、承認の検査から後を打つ。

<div class="check" markdown="1">

- 「どう作るか」でなく「何を守るか」の文になっているか
- 「守る原則（案）」が残っていないか

</div>

| 困ったとき | すること |
|---|---|
| FA1〜FA3 と出て、凍結できない | 足りない物（FA1）・番号と根拠の誤り（FA2）・確かめ方の無い原則（FA3）を直す |
| 「選んだ原則が無い」と知らされた | 凍結は止まらない。その機能に原則が要るなら、3 で選ぶ |
| 「開発側の仮置き（発注元の回答待ち）」と出る | 回答の無い決めが根拠である。回答が入ると、表示が変わる |
| 凍結の後に原則を変えたい | 番号を変えずに文を直す。やめるなら欠番にする |
| 凍結の後に何が変わったか見たい | `uv run python tools/function_anchor.py diff` を打つ。凍結した版の中身は、`diff` を `show FN-001` に替えて見る |

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 2 回目以降（改訂）

<p class="scene" markdown="1">場面: 問合せの回答・議事録が来た。要件が変わった。</p>

届いたファイルの置き方と取り込みは、[実行手順書](./runbook.md#s-客先の回答-議事録を反映する)にある。取り込んだ後に、設計を直す。

**1. 改訂を頼む**

```claude 案件のリポジトリ
/pj --mode 改訂 --input {ファイル}
```

起きること: 決めたことが決定の記録（`DC-NNN`）に入る。変わった要件と、影響のある文書が出る。影響のあるチームだけが、要件 → 設計 → テスト → 実装 → インフラの順に回る。

**2. PR を読む**

まだマージしない。テストの期待値を変えたときは、前と後の表が付いている。

**3. PR のブランチで、影響の確かめが残っていないかを見る**

```bash 案件のリポジトリ（PR のブランチ）
uv run python tools/impact.py --stage 受け入れ --record
uv run python tools/impact.py --stage 単体テスト仕様 --record
```

2 つとも打つ。直し忘れたシナリオは、受け入れの段でしか出ない。

起きること: 「要確認の組」と「後の段で確かめる組」の件数が出る。記録のファイル（`docs/00-project/impact-reviews.yaml`）も書き直される。残したままだと、凍結の検査（OB5）で止まる。

**4. 残りの確かめと、文書の作り直しを頼む**

```claude 案件のリポジトリ（PR のブランチ）
影響の要確認の組を確かめて、確認済にして。文書を作り直して、記録と一緒にこの PR に足して
```

起きること: 担当が組ごとに、直したか、直さなくてよいかを記録する。記録は案件概要にも出るので、文書を作り直さないと PR の検査で落ちる。3 をもう一度打ち、どちらも 0 件になったことを見る。

**5. 承認の検査と記録をしてから、PR をマージして凍結する**

[実行手順書](./runbook.md#s-設計を承認して-仕様書を凍結する)の、承認の検査から後を打つ。版の番号は 1 つ上げる。前が `spec/v1` なら、記録は `spec/v2`、凍結は `version=2` である。

まだ一度も凍結していなければ、記録と凍結は要らない。読んだらマージする。

「この機能は、いつ・誰が・何を根拠に決めたか」は、機能の行の `decided_by` → 決定の記録 → 根拠の問合せの順にたどれる。

<details class="note" markdown="1">
<summary>補足: 影響の範囲を手元で出すとき</summary>

```bash 案件のリポジトリ
uv run python tools/impact.py                         # 前回の設計が読んだ版からの変化と、影響のある所
uv run python tools/impact.py --from req/v1           # 比べる版を指定する
uv run python tools/impact.py --ids FN-012 --json     # この番号から下流をたどる
uv run python tools/impact.py --stage 設計 --record   # 確かめる組を、影響の記録に足す
uv run python tools/impact.py confirm "FN-012>specs/unit/main/rl-01.yaml" --by <呼び名> --result 直した
```

決定（`DC`）を変えただけでは、下流の組は出ない。出力の `affects` の番号を `--ids` に足して、下流を確かめる。

原本や台帳に書いたら、[手で直したファイルを `main` に入れる](./guide-pj.md#s-手で直したファイルを-main-に入れる)。

</details>

<details class="note" markdown="1">
<summary>補足: 確かめ済みの組が、もう一度「要確認」に戻るとき</summary>

影響の記録は、「変わった行」と「確かめる文書」の組で持つ。`--stage … --record` を打つたびに、記録の全部の組を今の原本と比べ直す。

| 起きたこと | 組 |
|---|---|
| 確かめた後に、元の行の中身がまた変わった | 戻る |
| 変更を取り下げた・元の行を消した・番号を付け替えた | 戻る |
| 注記の欄だけが変わった・決めてある言い換え（`renames.yaml`）だけだった | 戻らない |
| 何も変えずに、別の段で打ち直した | 戻らない |
| 受け入れのシナリオだけを変えた | 戻らない。シナリオは番号の行を持たないため |

打った段より前の段の組は「要確認」に戻る。後の段の組は「後の段で確かめる」と出る。

どの行の変化を見るかは、確かめる文書で変わる。

| 確かめる文書 | 見る行 |
|---|---|
| 設計（機能一覧・決定表など） | 決定と要件 |
| 受け入れのシナリオ・単体テストの仕様 | 決定と要件と設計 |

要件と同じ番号の機能で、設計の行だけを直したときは、受け入れの組だけが戻る。単体テストの組は、設計の段では「後の段で確かめる」と出て、受け入れか単体テスト仕様の段で「要確認」になる。確かめるまで、段を回すたびに出る。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 追加開発（合意した後の変更の要求）

<p class="scene" markdown="1">場面: 合意した後に、範囲・日程・費用か、機能の決まりを変えたい。</p>

変更の番号（`CR-NNN`）1 つから、理由・前と後・影響・承認・反映した版までたどれる。人がするのは、日程と費用の合意と承認である。

先に確かめること: GitHub の Actions に「変更の承認」がある。無い案件は、汎用版の 0.12.0 より前の形なので、[汎用版を同期して](./guide-ops.md#s-汎用版を直したとき-sync-projects)から始める。無いままでは 3 と 4 の承認を記録できない。

**1. 変更を起こし、中身を書いてもらう**

```claude 案件のリポジトリ
この変更を変更管理台帳に起こして、中身のファイルを書いて: {変えたいこと}
```

起きること: 変更管理台帳に 1 行増える。前と後の文・守る原則・受け入れの条件・決めてほしいことを書いたファイル（`docs/00-project/changes/CR-NNN.yaml`）ができ、PR が出る。

**2. 台帳の Excel を発注元に見せ、日程と費用を合意する**

「CR-NNN の中身」のシートに、前と後・影響する所・決めてほしいことが出ている。決まったことと、日程・費用・契約の扱いを台帳に書いてもらい、PR を `main` に入れる。そろっていない変更は、次の承認で断られる。

**3. 受託側の承認を記録する**

GitHub の画面で、Actions → 「変更の承認」（`change-approve`）→ Run workflow を押し、番号・承認か却下・側・人・日を入れる。

起きること: 承認の記録の PR が出る。新しい機能を足す件には、機能の番号もこのときに付く。1 本目を main に入れてから、2 本目に進む。番号が違っても 1 本ずつで、承認の PR が開いている間は、次の実行を理由を出して断る。この PR の枝には手で commit を足さない。

**4. 発注元の承認を記録する**

3 と同じ画面で、側を「発注元」にして実行し、PR を `main` に入れる。受託側と同じ名前では記録できない。断るときは、どちらかの側が「却下」を 1 回記録すれば決まる。

**5. 反映を頼む**

```claude 案件のリポジトリ
CR-NNN の承認が main に入ったので、原本に反映して、影響を確かめて
```

起きること: 後の文が要件と設計に入り、影響の確かめの記録（`change_log.py reviewed`）が残る。続けて[仕様書を凍結する](./runbook.md#s-設計を承認して-仕様書を凍結する)。凍結の後、台帳に反映した版が入る。

| 止まるとき | 理由 |
|---|---|
| 承認が `main` に入る前に、中身を原本へ移した | 承認していない変更が仕様に入る（CH11） |
| 承認した変更が原本に無いか、影響の確かめの記録が無いまま、凍結かフェーズの締めをした | 承認した中身が作られない（CH12） |
| 反映のときに、承認した変更が触る文を別の文にしたか、同じ欄に文を足すか消した | 承認していない文が仕様に入る（CH10） |
| 台帳の反映した版か入れる版を、`spec/v3` の形でない字で書いた | どの版かが決まらない（CH12） |
| 残す値の、残す先の項目の名前が、前からある項目か、ほかの残す項目と重なる | 足していないのに、反映したことになる（CH10） |
| 残す値の、残す先のデータが、そのマスタを指していない | 残す値を取れない（CH10） |
| 残すと決めた値を、画面・帳票・連携・API が今のマスタから出したまま、凍結した | 済んだ取引の表示が、マスタの変更で変わる（D34。今の値でよい項目には理由を書く） |
| 割り当てた機能の番号を、別の機能が先に使った | 承認した機能の番号が決まらない（CH10。後から来た機能の番号を付け替える） |
| 確かめの記録を、承認した変更が全部入る前に残そうとした | 入っていない変更を、反映したことにしてしまう |
| `main` に入った承認の欄・費用・日程・契約の扱い・中身を変えた | 承認した物と作る物が違う（CH13） |
| 「変更の承認」のほかの PR で承認の欄を変えた。または、承認の PR に commit を足した | 人の承認を通っていない |
| 先に承認を受けた件と、同じ文を直す件を承認しようとした | 先の件を反映すると、前の文が原本に無くなる（先の件の反映を待つか、先の件をやめる） |
| 理由・案・後の文などに、工数・人日・PR・AI などの社内の語がある件を承認しようとした | 承認の後は直せず、そのまま発注元の台帳に出る |
| 変更の記録なしで守る原則を変えたまま、凍結した | 原則が、人の承認を通らずに変わる（CH14） |

<details class="note" markdown="1">
<summary>補足: 承認した後に、直す・やめる・後の版に回すとき</summary>

`main` に入った承認と却下は動かない。

| したいこと | 方法 |
|---|---|
| 承認した中身や費用を直す | 新しい番号で起こし、中身の `withdraws` に前の番号を書いて承認を受ける |
| 承認した変更をやめる | 同じ。もう原本に入っていれば、前と後を逆にした変更も書く |
| 「やめる変更」をやめて、元の変更を生かす | 新しい番号で起こし、`withdraws` に「やめる変更」の番号を書いて承認を受ける。元の変更がまた効く |
| 消した文をもう一度足す | 新しい番号で起こして承認を受け、消す変更とは別の依頼で原本に入れる |
| 同じ文を直す件が 2 つある | 1 件にまとめる。分けるなら、先の件の反映の後に、今の文へ写し直してから承認を受ける |
| 次より後の版に入れる | 台帳の `target_version` に版（`spec/v3`）を書く。その前の凍結は止まらない。変更の 1 つでも先に原本へ入れた件は、残りの変更と影響の確かめの記録も要る。`withdraws` に書いた前の件は、入れる版に関わらず、承認で直ちに効かなくなる（もう原本に入っていれば、次の凍結までに前の文へ戻す）。次の版から A を B に替え、間の版は A のまま使うなら、`withdraws` を書かず、今の文 A から B へ直す件を後の版に入れる。A をすぐやめるときだけ `withdraws` を書く |
| 前から手で書いてきた台帳を使う | そのままでよい。中身のファイルが無く、`main` にある件は、書いてある判断を読む |

</details>

<details class="note" markdown="1">
<summary>補足: 手元で雛形と 1 件の全体を出すとき</summary>

```bash 案件のリポジトリ
uv run python tools/change_log.py add --title 件名 --by 依頼元 --content 中身 --reason 理由 --kind 変更   # 依頼を台帳に起こす
uv run python tools/change_log.py draft --cr CR-001 --at FN-010:rules:2        # 前の文を原本から写した雛形
uv run python tools/change_log.py draft --cr CR-002 --at FN-010:principles:1   # 守る原則を変える件
uv run python tools/change_log.py show CR-001                                  # 理由・前と後・影響・承認・反映した版
uv run python tools/change_log.py reviewed CR-001 --by 設計の担当              # 影響を確かめ終えた記録
```

</details>

<details class="note" markdown="1">
<summary>補足: 承認の PR を、責任者が必ず見るようにするとき</summary>

GitHub の枝の保護で、`main` に「コードオーナーのレビューを必須にする」を入れる。入れないと、`CODEOWNERS` の台帳の行は効かない。

</details>

<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>

## 作る成果物

人が読む文書（`deliverables/`）。

| ID | 名前 |
|---|---|
| `DOC-D01`・`DOC-D02` | 方式設計書・モジュール設計書 |
| `DOC-D03` | 基本設計書（業務ごとに 1 ファイル） |
| `DOC-D11`〜`DOC-D18` | 機能・バッチ・画面・帳票・外部 IF・API・エンティティの一覧と、CRUD マトリックス |
| `DOC-D19` | テーブル一覧 |
| `DOC-D21`〜`DOC-D26` | 機能・バッチ・画面・帳票・IF の詳細設計書と、テーブル定義書（1 件 1 ファイル） |
| `DOC-D04`・`DOC-D10`・`DOC-D27` | 移行設計書・データ移行の対応表・移行ツール詳細設計書（移すデータがある案件だけ） |
| `DOC-I02`・`DOC-I11`・`DOC-I12` | インフラ設計書・環境一覧・パラメータシート |
| `DOC-T04` | 単体テスト仕様書（1 機能 1 ファイル） |
| `DOC-T03`・`DOC-T08`・`DOC-T10` | 内部結合・外部結合・総合のテスト仕様書 |
| `DOC-T09` | 受入テスト仕様書（原本 `acceptance-tests.yaml` があるときだけ） |

原本と、AI が読む設計書。

| 中身 | 置く所 |
|---|---|
| 方式・使う技術 | `docs/02-design/00-architecture/` |
| 機能・バッチ・画面・帳票・外部 IF・データ・モジュール | `docs/02-design/01-functions/`〜`05-modules/` |
| 結合から受入までのテスト | `docs/02-design/06-tests/` |
| インフラ設計（インフラのチームが写す、ただ 1 つの原本） | `docs/02-design/07-infra/infra-design.yaml` |
| エンティティ・API・画面・決定表 | `specs/design/main/` |
| 受け入れのシナリオと、単体テストの仕様 | `specs/features/`・`specs/unit/` |

### 書くと設計書に出る任意の欄

当てはまる案件だけが書く。書かない案件の設計書は変わらない。

| 案件の形 | 原本に書く欄 | 設計書に出る物 |
|---|---|---|
| プログラムを置く構成要素が分かれる（API と画面、夜間の処理など） | `modules.yaml` の全部の行の `container` | モジュール設計書の「構成要素」の列 |
| 外とのつなぎに、項目の形を決めるファイルがある（gRPC・メッセージ・SOAP など） | `interfaces.yaml` の行の `agreement` | IF 詳細設計書の「取り決めのファイル」「設計書との照合」の 2 行 |
| システムの API が HTTP でない | `architecture.yaml` の `http_api: false` | API 一覧の表の「該当なし」。取り決めのファイルがあるつなぎがあれば、示し先の 1 文も出る |

欄の書き方は、配られる `design-docs` の `schemas.md` にある。書き忘れと食い違いは、仕様の検査（D5・D26）が知らせる。

## 見本

試しの案件（架空の医療機器の卸の販売管理。公開リポジトリ）の成果物である。HTML は[試しの案件のサイト](https://sas-sasao.github.io/growthnow-trial-app/)、ほかは GitHub のファイル画面で開く。

| ID | 名前 | 見本 |
|---|---|---|
| `DOC-D01` | 方式設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D01_%E6%96%B9%E5%BC%8F%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |
| `DOC-D03` | 基本設計書（業務の一覧） | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8_%E6%A5%AD%E5%8B%99%E3%81%AE%E4%B8%80%E8%A6%A7.html) |
| `DOC-D03` | 基本設計書（受注） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D03_%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88%E6%9B%B8/BP-01_%E5%8F%97%E6%B3%A8.xlsx) |
| `DOC-D11` | 機能一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7/DOC-D11_%E6%A9%9F%E8%83%BD%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D13` | 画面一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7/DOC-D13_%E7%94%BB%E9%9D%A2%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D17` | エンティティ一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7/DOC-D17_%E3%82%A8%E3%83%B3%E3%83%86%E3%82%A3%E3%83%86%E3%82%A3%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D18` | CRUD マトリックス | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9/DOC-D18_CRUD%E3%83%9E%E3%83%88%E3%83%AA%E3%83%83%E3%82%AF%E3%82%B9.xlsx) |
| `DOC-D19` | テーブル一覧 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7/DOC-D19_%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%E4%B8%80%E8%A6%A7.xlsx) |
| `DOC-D21` | 機能詳細設計書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D21_%E6%A9%9F%E8%83%BD%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/FN-001_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-D23` | 画面詳細設計書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/32-%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88/DOC-D23_%E7%94%BB%E9%9D%A2%E8%A9%B3%E7%B4%B0%E8%A8%AD%E8%A8%88%E6%9B%B8/SC-01_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-T03` | 内部結合テスト仕様書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/40-%E3%83%86%E3%82%B9%E3%83%88/42-%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/42-%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T03_%E5%86%85%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.xlsx) |
| `DOC-T08` | 外部結合テスト仕様書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/40-%E3%83%86%E3%82%B9%E3%83%88/43-%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.html)・[Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/43-%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/DOC-T08_%E5%A4%96%E9%83%A8%E7%B5%90%E5%90%88%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8.xlsx) |
| `DOC-T04` | 単体テスト仕様書（受注登録） | [Excel](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/40-%E3%83%86%E3%82%B9%E3%83%88/41-%E5%8D%98%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88/DOC-T04_%E5%8D%98%E4%BD%93%E3%83%86%E3%82%B9%E3%83%88%E4%BB%95%E6%A7%98%E6%9B%B8/FN-001_%E5%8F%97%E6%B3%A8%E7%99%BB%E9%8C%B2%EF%BC%88%E5%96%B6%E6%A5%AD%E4%BA%8B%E5%8B%99%EF%BC%89.xlsx) |
| `DOC-I02` | インフラ設計書 | [HTML](https://sas-sasao.github.io/growthnow-trial-app/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.html)・[PowerPoint](https://github.com/SAS-Sasao/growthnow-trial-app/blob/main/deliverables/30-%E8%A8%AD%E8%A8%88/31-%E5%9F%BA%E6%9C%AC%E8%A8%AD%E8%A8%88/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8/DOC-I02_%E3%82%A4%E3%83%B3%E3%83%95%E3%83%A9%E8%A8%AD%E8%A8%88%E6%9B%B8.pptx) |

## 確かめていないこと

- 「進めて」から凍結までを、1 つの案件で通して回すこと
- 一部だけの凍結で、関わる指摘を取りこぼさないか。一部だけの凍結そのものは、試しの案件で 3 回動いた
- 「変更の承認」（`change-approve`）を GitHub の上で起動すること（手元で、記録の中身と断る条件だけを試した）

<details class="history" markdown="1">
<summary>経緯</summary>

- 2026-12-21 に、実行手順書から分けた。同じ日に、テストの抜けの点検を足した
- クラウドの構成図の原本が無いと、エラー（I4）で止まる（2026-12-21）

</details>
