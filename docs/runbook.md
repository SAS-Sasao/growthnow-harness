# 実行手順書

| 項目 | 内容 |
|---|---|
| 作成日 | 2026-12-19 |
| 対象 | 汎用版 0.2.0 |
| 読む人 | 案件を始める PM・設計の担当・インフラの担当 |
| 関連 | [汎用版ハーネスの設計](./harness-design.md) |

この手順書は、汎用版から案件のリポジトリを作り、AI のチーム（要件定義・設計・実装・インフラ）を動かすまでの手順をまとめたものである。各コマンドで何を聞かれ、何が出来るかを順に書く。

打つ場所は枠の見出しで分ける。**ターミナル**は Ubuntu（WSL 可）のシェルで打つもの（行頭の `$` は打たない）。**Claude Code** は、ターミナルで `claude` を起動した後の入力欄で打つもの（行頭の `>` は打たない）。枠の右上の「コピー」で、打つ文字だけを写せる。

## 1. 全体の流れ

| # | どこで | 誰が | 何をする | コマンド |
|---|---|---|---|---|
| 1 | 汎用版 | PM | 案件のリポジトリを作る | `/new-project` |
| 2 | 案件（アプリ） | PM | 要件定義を回す | `/pj`（入口: 初回、範囲: 要件定義まで） |
| 3 | GitHub | PM | 要件を承認する（タグ `req/vN`） | Actions の `req-release` |
| 4 | 案件（アプリ） | 設計の担当 | 設計を回す | `/pj`（範囲: 設計まで） |
| 5 | GitHub | PM・業務の担当 | 設計を承認し、仕様書を凍結する（タグ `spec/vN`） | Actions の `spec-release` |
| 6 | 案件（アプリ） | Actions | 環境を用意し、実装のループを回す | Issue にラベル `loop:run` |
| 7 | 案件（インフラ） | インフラの担当 | 環境を作り、反映する | `/infra-team` |
| 8 | GitHub | PM | 受入（E2E のエビデンスを見て PR を承認する） | PR の承認 |
| 9 | 案件 | PM | 回答・議事録が来たら直す（2 回目以降） | `/pj`（入口: 改訂） |
| 10 | 汎用版 | 汎用版の担当 | 汎用版の改善を案件へ配る | `/sync-projects` |

人のフェーズゲート（3・5・8）を越えないと、次のチームは動かない。タグを打てるのは workflow だけで、手で打つと hooks と設定が止める。

## 2. 準備

### 2.1 手元

| もの | 確かめ方 | 備考 |
|---|---|---|
| Ubuntu（WSL 可） | `uname -a` | 開発の既定は Ubuntu と Docker |
| git・GitHub CLI | `gh auth status` | リポジトリを作る・PR を出すのに使う |
| uv | `uv --version` | Python 3.12 と検査の道具を入れる |
| Claude Code | `claude --version` | |
| Docker | `docker compose version` | 実装の前に `env-engineer` が環境を作る |
| Plugin `frontend-design` | `claude plugin install frontend-design@claude-plugins-official --scope project` | 案件のリポジトリを clone するたびに 1 回。設定で有効にしてあっても、手元に入れないと使えない |

道具が揃っているかは、まとめて次で確かめられる。

```bash 手元（どこでも）
uname -a
gh auth status
uv --version
claude --version
docker compose version
```

案件のリポジトリを初めて開くときは、対話の `claude` を 1 回起動し、フォルダを信頼するかの確認で「信頼する」を選ぶ。信頼していないフォルダでは、ヘッドレス（`claude -p`）のとき `.claude/settings.json` の許可が無視される。

```bash 案件のリポジトリ（clone した直後に 1 回）
cd ~/{name}
uv sync
claude plugin install frontend-design@claude-plugins-official --scope project
claude                                  # 起動したら「信頼する」を選び、/exit で抜ける
```

### 2.2 Agent Teams（使うときだけ）

手元だけの設定 `.claude/settings.local.json`（Git に入れない）に書く。

```json .claude/settings.local.json
{ "env": { "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1" } }
```

使わないときは、チームの Skill が同じ名前の Subagent を順に呼んで動く。

### 2.3 GitHub の secret と変数

| 名前 | 種類 | どこで | 何に使う |
|---|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | secret | アプリ | 実装のループ（`build-loop`）。手元で `claude setup-token` を実行して作る |
| `VERCEL_TOKEN` | secret | アプリ・インフラ | PoC の反映（名前は仮） |
| `VERCEL_ORG_ID`・`VERCEL_PROJECT_ID` | 変数 | アプリ | PoC の反映（名前は仮） |
| `NEON_API_KEY` | secret | アプリ・インフラ | PoC の DB（名前は仮） |
| `NEON_PROJECT_ID` | 変数 | アプリ | PoC の DB（名前は仮） |
| AWS のロールの ARN | 変数 | インフラ | OIDC で AWS に入る。長期の鍵は置かない |
| `AWS_DEPLOY_ROLE_ARN` | 変数（environment `production`） | アプリ | 実装チームのデプロイのモード `aws`（workflow `deploy`）が OIDC で引き受けるデプロイのロール（名前は仮。環境の記録の `github` で変えられる） |
| environment `poc`・`production` | 環境 | アプリ | workflow `deploy` の PoC・AWS の job。`production` は人の承認 |
| environment `production` | 環境 | インフラ | AWS への反映の前に、人の承認を求める |

## 3. 案件のリポジトリを作る（`/new-project`）

汎用版のリポジトリで `claude` を起動し、`/new-project` を実行する。聞かれるのはメタ情報だけで、要件の中身は聞かれない（それは案件のリポジトリの `/pj` で聞かれる）。

```bash 汎用版のリポジトリ
git clone https://github.com/SAS-Sasao/growthnow-harness.git ~/growthnow-harness   # 初回だけ
cd ~/growthnow-harness
git pull
uv sync
claude
```

```claude 汎用版のリポジトリ
/new-project
```

| 問い | 選択肢（先頭が既定） |
|---|---|
| リポジトリ名 | `{案件}-app` の形（owner は既定 `SAS-Sasao`） |
| 公開範囲 | 非公開 / 公開。公開なら、顧客名と実際の案件の情報は入れない |
| 案件の型 | standard（新規・フルスクラッチ）/ migration（既存システムの置き換え） |
| インフラのリポジトリ | 後で作る / 同時に作る（`{名前}-infra`） |
| 文書を Pages に出すか | 出さない（非公開なら推す）/ 出す（公開なら推す）。非公開でも Pages のサイトは公開になることがある |
| 案件の名前・発注元の呼び方・clone 先 | 自由入力（顧客は記号を推す） |

答えを復唱したあと、まず dry-run で、作る場所・配るファイルの件数・置き換える値を見せる。よければ実行する。

出来るもの:
- GitHub のリポジトリ（トピック `growthnow-project` 付き）と、ラベル（`team:*`・`gate:*`・`loop:*` など）
- 担当・Skill・hooks・検査・Actions 一式と、案件の情報を入れた `CLAUDE.md`・`project.yaml`
- `.harness/lock.yaml`（どの版の汎用版から作ったかと、配ったファイルの記録。手で直さない）

コマンドで直接作るときの形:

```bash 汎用版のリポジトリ
uv run python bin/new_project.py --payload app --repo SAS-Sasao/{name} --visibility private --pages off \
  --dest ~/ --var PROJECT_NAME={案件の名前} --var CUSTOMER={発注元の呼び方} \
  --var PROJECT_TYPE=standard --var INFRA_REPO= --dry-run
```

## 4. 案件を回す（`/pj`）

案件のリポジトリで `claude` を起動し、`/pj` を実行する。ここからの作業は、すべて案件のリポジトリのチームで行う。

```bash 案件のリポジトリ
cd ~/{name}
git pull
claude
```

```claude 案件のリポジトリ
/pj
```

### 4.1 聞かれること

| 問い | 選択肢（先頭が既定） | 既定の出し方 |
|---|---|---|
| 入口 | 初回 / 改訂 / PoC / 続き / 壁打ち | フェーズゲートのタグと原本の YAML が無ければ初回。選択肢は一度に 4 つまでなので、当てはまらないものを 1 つ外して出る（外れたものも「その他」に書けば選べる） |
| どこまで進めるか | 要件定義まで / 設計まで / 実装まで / インフラまで | 前回の実行で止まったところの次 |
| 環境 | PoC は Vercel + Neon / AWS まで作る / 作らない | 「インフラまで」のときだけ聞かれる |
| 入力と上限 | 前回と同じ / パスを指定する | RFP・問合せの回答（Excel）・議事録のパス。実行時間の上限は**既定 180 分** |

答えは `docs/00-project/runs/` に実行の記録として残り、次に起動したときの既定になる。引数で渡せば聞かれない。

```claude 案件のリポジトリ
/pj --mode 初回 --until req --input samples/rfp/xxx.md --limit 180
```

### 4.2 要件定義（初回）

| 段 | 担当 | 出すもの（`docs/01-requirements/`） |
|---|---|---|
| 1 何を作るか | `req-elicitor`・`stakeholder-analyst`・`scope-analyst` | `00-input/`（RFP 項目・入力の整理）・`01-requests/`（要望・スコープと未決）・`shared/`（用語の候補・問合せ） |
| 2 業務要件 | `biz-analyst` | `02-business/`（業務要件・業務フロー・ステークホルダー） |
| 3 システム要件 | `fr-analyst`・`nfr-analyst`・`system-architect`・`data-architect` | `03-system/`（機能要件・非機能要件・アーキテクチャ全体図・技術スタックの案・**データモデル（概念）**〈`data-model.yaml` → DOC-R04。data-architect は機能要件が書けてから〉） |
| 4 計画 | `pm-planner`・`risk-manager`・`estimator`・`test-planner`・`migration-planner`・`infra-planner` | `04-plan/`（PJ 計画・課題とリスク・見積もり・全体テスト計画と総合テストの観点・移行計画・**インフラ方針**〈`infra-policy.yaml` → インフラ方針書 DOC-I01〉） |
| レビュー | `req-reviewer`（観点ごとに採点） | 点と指摘。不合格なら 1 回だけ直して採点し直す |

最後に検査（`spec_check`）→ 人が読む形の生成（`render.py`）→ ドラフトの PR まで進んで止まる。PR には、検査の結果・レビューの点・問合せと未決・確かめていないことが書かれる。

#### 大規模: システム要件定義書をサブシステムごとに分ける（`/req-team --mode 分割`）

機能要件が 60 件・画面が 30 枚を超える、開発側のチームが 2 つ以上ある、といった大規模の案件では、システム要件定義書を「全体の版」と「サブシステム別の版」に分ける。分けなければ今までどおり 1 冊で作る。

| 決めること | 目安 |
|---|---|
| 何本に分けるか | 2〜6 個。業務のまとまりで切り、1 つの業務を 2 つに割らない。`uv run python tools/subsystems.py survey` で業務ごとの機能・画面の数と使う人を見て決める |
| 各サブシステムの名前・範囲・持ち主 | 名前は版の題になる（「システム要件定義書（受注と出荷）」）。持ち主は開発側のチームの呼び名 |
| 共通の部分の持ち主 | ログイン・メニュー・非機能要件・アーキテクチャ・技術スタック・用語は共通の部分。全体の版に載り、アーキテクトが持つ |

1. リードが PM と分け方を決め、`system-architect` が `architecture.yaml` に `subsystems` を書く（形は req-docs の `schemas.md`「サブシステム」）
2. `uv run python tools/subsystems.py suggest` が、機能要件の業務・画面の業務と載る機能から割り当ての案を出す。PM と直してから `apply` で原本に書く
3. 段 3 以降は、サブシステムごとに `fr-analyst` を立てて並べて回せる。共通の行は `system-architect`・`nfr-analyst` が持ち、サブシステムの担当は直さない
4. 検査の H（割り当て漏れ H1・知らないサブシステム H2・定義の形 H3）を 0 にする。ふだんは警告、要件の承認（`--release req`）ではエラー
5. `render.py` が全体の版（DOC-R02。0 章にサブシステムの構成の図・一覧・やり取り）とサブシステム別の版（DOC-R02-SS01 …）を HTML・PowerPoint・Excel で作り、成果物一覧にも並べる。全体の版とサブシステム別の版の両方を visual-check で見る

詳しい手順は `/req-team` の `references/subsystems.md`。

**名前は業務用語の複合名詞で付ける**（オーナー指摘 102、2026-12-20）。業務・業務の区分・機能・画面・帳票・バッチ・外部 IF の名前と用語集の用語は「受注受付」「受注確認」「出荷指示」「在庫引当」「請求締め」の形にし、「受注の受け付け」のような「〜の〜」の言い換えや文（「注文を受ける」）にしない。言葉が曖昧にならないため。補いは括弧書き（「受注登録（営業事務）」）、説明の文は平易なまま。名前に使う用語は用語集に足す。spec_check の T4（警告）が合わない名前と案を出す（`uv run python tools/naming.py 受注の受け付け` で案だけ見られる）。名前を変えても ID は変えない。

### 4.3 人が読む成果物（`deliverables/`）

人が読む成果物は、原本の YAML（`docs/`）とは分けて `deliverables/` に出る。Git で管理し、GitHub Pages でブラウザから読む。

```text
deliverables/             人が読む成果物（生成物。手で直さない）
  index.html              成果物一覧（入口）
  DOC-X01_成果物一覧.xlsx
  00-common/              横断（用語集・RFP 対応表）
  10-pm/                  PJ 管理（PJ 計画書・WBS・問合せ・課題・リスク・決定の記録）
  20-requirements/        要件定義（業務要件・システム要件・デジタル庁様式・IPA 活用シート）
  30-design/              設計
  40-test/                テスト
  50-build/               実装（受入のエビデンス）
  60-infra/               インフラ
  assets/                 共通の CSS・JS・アイコン
docs/                     原本の YAML・目録・様式と選択肢の設定（人が直接読むものではない）
```

- フォルダは成果物 ID の工程の文字で決まる（`DOC-R…` は `20-requirements/`）。同じ文書の HTML・PowerPoint・Excel は同じフォルダに並ぶ
- ファイル名は `{成果物 ID}_{名前}.{拡張子}`。版はファイル名に入れず、表紙と成果物一覧に出す
- **文書は「図で見せる層」と「詳細で決める層」の 2 層で作る**。章ごとに図（業務フロー・体制図・ステークホルダーの関係図・アーキテクチャ全体図〈技術のアイコンつき〉・ガントチャート・見積の内訳など）と詳細の表が対になり、図の要素は ID で詳細の行にリンクする。図と表は同じ YAML から出るので食い違わない
- **ステークホルダーの関係図は体制図の配置で描く**（2026-12-20 オーナー指摘）。左に発注元、右に開発側（発注元と開発側の 2 つの側の体制図と同じ）、上から決める人・窓口と PM・担当。社外の関係者（発注元の取引先・関係する外部）は 2 つの側の外の帯（下）に置く。組織の上下は配置で示し、会議は線でなく出る人の箱の番号の札、線はやり取りだけ（同じ組は 1 本、ある側の全員へは側の枠へ 1 本）。段は stakeholders の `level` で直せる
- **Pages で読む**: `https://{owner}.github.io/{リポジトリ}/`。main の文書がトップ、開いている PR の文書は `pr/{番号}/` にプレビューとして出る（「まだ承認していない」の帯つき）。PR の画面では HTML は描画されない
- **非公開のリポジトリでも、Pages のサイトは公開になることがある**（GitHub のプランによる）。顧客の情報を出してよいかを先に決める（`/new-project` の Q5）


```bash 案件のリポジトリ
uv run python tools/render.py            # deliverables/ に書く（HTML・PowerPoint・Excel・公的な様式。入口はこの 1 本）
uv run python tools/render.py --check    # 生成物が無い・古い・記載事項の網羅に残りがある、ならエラー
```

`deliverables/` に、工程ごとのフォルダ（`10-pm/`・`20-requirements/` など）に分けて `docs/documents.yaml` の様式どおりの文書が出る。生成した文書も Git で管理し、チームは原本の YAML と一緒にコミットする。

| 文書の種類 | 形式 |
|---|---|
| 自前の様式の文書（PJ 計画書・業務要件定義書・システム要件定義書・方式設計書） | HTML と **PowerPoint**（対応表は `templates/slides/p01・r01・r02・d01.yaml`）。Word は作らない（案件で `formats` に `docx` を足せば出る） |
| 業務要件定義書の補足 | Excel（業務一覧〈A3 横〉と、縦の全体業務フロー〈A3 縦。人とシステムは 8 列以内にまとめる〉） |
| データモデル（概念）（DOC-R04） | HTML と Excel（主題領域の関係図・主題領域ごとの図〈Excel は画像のシート〉・主題領域の一覧・関連の一覧・エンティティ一覧・業務 × エンティティ・種類の分け方）。ER・DDL の前の段で、属性は持たない。基本設計のエンティティ一覧（DOC-D17）へ引き継ぐ |
| 一覧・台帳（成果物一覧・問合せ一覧・WBS・課題・リスク） | Excel（と HTML） |
| 基本設計の一覧（機能・バッチ・画面・帳票・外部 IF・API・エンティティ・CRUD）と結合テスト仕様書 | HTML と Excel（表紙・目次・章ごとのシート。一覧の行から個別の設計書へリンク） |
| 個別の設計書（機能設計書・バッチ設計書・画面設計書・帳票設計書・IF 設計書・エンティティ定義書・移行ツール設計書）と単体テスト仕様書 | Excel（1 件 1 ファイル。`deliverables/30-design/機能設計書/FN-001_受注登録.xlsx` の形。成果物一覧には「機能設計書（N 件）」の 1 行） |
| WBS（自前の様式。DOC-P02） | Excel（フェーズごとのシートに L1〜L5 の段・予実・遅延・日単位の線表、別紙に集計とグラフ・休日） |
| 公的な様式（デジタル庁 DS-120・IPA 非機能要求グレード） | 様式どおりの Word・Excel |

`render.py --check` は、目録の `formats` に書いた形式のファイルが無い・原本や生成器・様式・対応表が作った後に変わった・要件定義ガイドの記載事項に受け持ちの無いものがある、のどれかでエラーにする（「パワポが作られていない」をここで止める）。

**人が読む面の書き方（オーナー方針 2026-12-19）**:
- 名前が主・ID は従。図の箱・表のセル・スライドに ID や番号だけを置かない（「受注（BP-01）」の形）
- 人は ID でなく呼び名（「SH-16」ではなく「開発側の PM」）。生成器は `tools/people.py` を通す
- 説明・規則・例外の文に ID を並べない。他の機能・業務は名前で書き、問合せ・RFP の出所は専用の列とリンクで出す
- YAML のファイル名・項目名を出典・参照として書かない（文書どうしの参照と RFP の箇所は書く）。どの文書がどの YAML から作られたかは社内向けの `deliverables/_trace.html` にあり、Pages には出さない
- 目的・背景は段落の文章（箇条書きにしない。同じ根拠の文は 1 段落にまとめ、根拠は段落の後ろに小さく出す）。前提・制約など文で読む項目は箇条書きの文、ID と複数の属性で比べる項目だけ表。表は横に長くてよく、文の列を広く取る
- 崩れの検査（`visual_check`）は、人の ID・YAML の名が見える、線が箱や札を横切る、を致命にする

Word・Excel は、公的な様式（デジタル庁 DS-120 の要件定義書標準テンプレート・PJ 計画書・WBS・課題管理、IPA 非機能要求グレードの活用シート）にも流し込む。様式は汎用版の `templates/public/`（出典と使用条件は同じ場所の `NOTICE.md`）。

顧客の指定の様式があるときは、案件のリポジトリの `docs/templates/` に様式のファイルと対応表 `templates.yaml` を置く。置いた文書は公的な様式の代わりにそれを使い、様式にしか無い文書も足せる。書き方は `docs/templates/README.md`。

文書の一覧は成果物一覧（`DOC-X01_成果物一覧.xlsx` と `index.html` の先頭）で見る。ID の付け方は凡例（同じブックの「凡例」シート、詳しくは設計書 §5.1）にある。Excel のステータスなどはプルダウンで選ぶ（選択肢は `docs/lists.yaml`）。

生成した文書は、コミットの前に見た目を確かめる。チームの最後には自動で入るが、手元で回すときは次のとおり。

```bash 案件のリポジトリ
uv run python tools/visual_check.py             # deliverables/ を撮って崩れを見る（画像は .claude/state/visual/）
```

**手元の Windows に Office（PowerPoint・Word・Excel）があれば、本物の Office で画像にする**（WSL から PowerShell の COM で動かす。`uv run python tools/office_export.py --check` で使えるかが分かる）。LibreOffice では出ない崩れ（PowerPoint の線のずれ・表の行の高さ）があるため、Office があればそちらが既定になる（`--engine auto|office|libreoffice`）。CI と Office の無い手元では LibreOffice で描く。

LibreOffice は sudo が使えれば `sudo apt-get install -y libreoffice-writer libreoffice-calc libreoffice-impress`。使えなければ、公式の deb をホームの下に展開して `soffice` を PATH に通す。

```bash 手元（sudo なし）
curl -LO https://download.documentfoundation.org/libreoffice/stable/{版}/deb/x86_64/LibreOffice_{版}_Linux_x86-64_deb.tar.gz
tar xzf LibreOffice_{版}_Linux_x86-64_deb.tar.gz
mkdir -p ~/.local/opt/libreoffice ~/.local/bin
for f in LibreOffice_*_deb/DEBS/*.deb; do dpkg -x "$f" ~/.local/opt/libreoffice; done
ln -sf ~/.local/opt/libreoffice/opt/libreoffice*/program/soffice ~/.local/bin/soffice
soffice --headless --version
```

どの YAML がどの文書の何章になるかは、各 YAML の先頭の `meta.renders_to` に書いてある。1 つの YAML が複数の文書の元になってよい。

**体裁（字体・色・表）は `templates/style.yaml` の 1 か所で決める**。自前の様式（PJ 計画書・業務要件定義書・成果物一覧など、公的な様式の無い文書）は、HTML・Word・Excel・PowerPoint とも同じ字体（BIZ UDPゴシック）・同じ 5 色・同じ表の作り（見出しの行だけ薄い藍の網、縦罫なし、行の区切りは細い横線、数は右寄せ、空欄は「—」、TBD は太字と下線）になる。公的な様式と発注元の様式は、その様式の体裁を守る（様式に無い所に足す表・シートだけ合わせる）。体裁を変えたいときは `style.yaml` を直し、生成器のコードは直さない。

**PJ 計画書の先頭には大日程（フェーズ単位・1 か月 1 列・矢羽根）が出る**。原本は `plan.yaml` の `master_schedule`（フェーズごとの始めと終わりの月・WBS・フェーズゲート・仮か）。無ければ WBS の一番上の階層から作り、その旨を注記する。月が決まっていない端は破線と「未決」の札。HTML の図・Excel の表（シート「大日程」）・PJ 計画書のスライドで同じものが出る。里程標が多いときは月の列に◆と短い名前を 2 段まで置き、入らない分は「里程標の一覧」に出す。

**詳細な WBS は Excel（DOC-P02）で持つ**（2026-12-20）。PJ 計画書の WBS は大日程（`schedule` の上の段）までで、細かい作業は `plan.yaml` の `wbs` に書く（形は `schemas.md` の「詳細な WBS」）。1 行 = 1 つの成果物（L1 フェーズ・領域〈アプリ・インフラ・共通〉・L2 作業範囲・L3 タスク・L4 成果物）で、L5 の作業（作成・内部レビュー・内部指摘の修正・客先レビュー・客先指摘の修正）は書かなければ自動で展開する。Excel はフェーズごとのシートで、左端は L1 の列。WBS 番号（目次と同じ形の「2」「2-1」「2-1-1」…。会議で行を指す番号）は表に置かず、別紙「WBS 番号の一覧」に 1 行 1 件で出す（フェーズのシートの行とは「シート」と「元の順」でつながる。2026-12-20 オーナー指摘 106）。L1〜L4 と領域は、その段の行と下の全部の行に値を入れ（絞り込みに使える）、同じ値が続くかたまりの最初の行だけ黒字で狭い幅の列から右の空いた列へはみ出して読ませる。2 行目からは字を背景の色にして見せない（条件付き書式。並べ替え・絞り込みの後も最初の見える行が黒になる。オーナー指摘 108）。文の列は折り返さず 1 行。領域は L1 の行の下と領域が変わる所に挟んだ「領域の行」（下の作業のまとめを持つ）から始まる。行と列のグループ（＋／−）は付けない（106）。段と元の順（並べ替えの後に戻すキー）は遅延の右の隠した列に持つ。チームと担当者は別紙「チームと担当者」の一覧から選ぶ（入力規則。増えたら一覧の下に足す。オーナー指摘 109）。左の表の幅は試しの案件で約 760〜870px（1920px の画面の 4 割強。日付の列は畳めない）。担当は「チーム」（`by`・`reviewer`・`approver`）と「担当者」（`person`。個人名）の 2 列で、`by` が無く `person` だけの行は PJ の体制（`team` の `who`）から担当者の所属を引く（引けなければ空で spec_check の W2）。チームと担当者は短い呼び名で出し（SH の ID なら `stakeholders.yaml` の `abbr` → `label` → `role` の順。`abbr` は WBS の狭い列だけに使う 8 字までの略した呼び名）、元の呼び名と違えばセルのコメントに元の呼び名を入れる。呼び名が全角 8 字分を超えると spec_check が W3 の警告で `abbr` を書くよう促す。L1〜L4 の名前は担当者の列まで（状況から右はまとめの数式）しかはみ出せないので、入りきらないシートは L5 作業の列を広げる（略さない）。そのときは spec_check の W4 が原本に短い名前を書くよう促す。総合テストの行は、要件と観点の短い名前（`label`）を先に使い、観点の問いの文は行の `note`（L4 のセルのコメント）に回す。日付の 4 列は短い形で見せる（セルの値は日付のまま）: そのシートの作業の日付が 1 つの年に収まれば `m/d` で見出しに年（「予定の開始（2027）」の形）、年をまたげば `yy/m/d`。L5 の作業の名前が既定の 5 つより長いときは「（2 回目）」を「 2」に縮め、元の名前はセルのコメントに入れる。見出しの上に色の凡例（本体と同じ塗りの見本のセル＋意味。線表の予定・実績・遅れ・土日と休日・今日、L1 の行の網、食い違いの印、遅延の赤字）、L1〜L4 の行は L5 のまとめの数式（遅延はまとめの予定の終了と実績の終了の差）、遅延（日）が 1 以上は赤字、右にそのフェーズの期間の日単位の線表（上の段 = 予定・下の段 = 実績。日付を直せば伸び縮みし、予定の終了を過ぎた実績は赤）。別紙「集計」は状況・フェーズ・領域別の件数と完了の割合、チーム別と担当者別の件数と遅れ（遅れは赤字）、レビューと指摘の修正の件数、予定と実績の累計の線のグラフ。遅延は既定で暦日、「休日」のシートで営業日に切り替えられる。担当が日付・状況を直して使う台帳で、印刷は A3 横で幅 1 頁（線表は縮む）。見本は `templates/sheets/sample-wbs.yaml`（`uv run python tools/wbs_sheet.py --sample out.xlsx`）。

**客先レビューの指摘は成果物ごとのレビュー指摘表（DOC-P15。Excel の台帳）で管理し、台帳は共有の場（SharePoint 等）で客先と回す**（2026-12-20 オーナー指摘 111）。要件定義・基本設計の成果物ごとに 1 つで、リポジトリには空の雛形だけを置く（`deliverables/10-pm/_review/雛形/`。`render.py` が無いときだけ作り、上書きしない）。雛形を共有の場に置いて客先と回し、取り込むときは共有の場から落とした台帳を `deliverables/_incoming/review/` に置いて、`uv run python tools/review_sheet.py check`（台帳・行・欄を示した確認の一覧）→ `import`（集計・WBS の案・対応が要る修正依頼の一覧）→ `import --apply` と回す（入口は doc-import の Skill）。取り込むと、成果物ごとに最新の台帳が `_review/取り込んだ台帳/` に入り、全成果物を並べた「レビュー指摘の集計」を作り直し、置いた台帳は `_incoming/done/{日時}/review/` に移る。WBS は、その成果物に当たる行が 1 本のときだけ「客先レビュー」「客先指摘の修正」の空いた欄を書く（人の値は上書きしない。章ごとの行に分かれているときは案だけ出す）。指摘は対応ステータスを完了か対応しない（客先が合意したもの）にし、客先が完了確認日を入れて閉じる。その成果物の台帳の残り（完了・対応しない以外）が 0 件で客先レビューは完了。形は `schemas.md` の「客先のレビュー指摘表」。

**設計以降の WBS は設計の単位で細かくする**（2026-12-20）。実装は L3 = 画面（画面の無い処理は帳票・バッチ・外部 IF・モジュール）・L4 = 機能名・L5 = 実装・単体テスト作成・単体テスト実施・コードレビュー・指摘の修正。基本設計（L4 = 画面設計書・機能設計書など）・詳細設計（L4 = 単体テスト仕様書）も同じ L3 でつながり、結合テストは L3 = シナリオ・L4 = パターン、総合テストは L3 = 要件・L4 = 観点。行は `uv run python tools/wbs_plan.py from-requirements`（要件の承認の後。想定の画面と機能要件から仮の行）と `from-design`（設計の終わり。設計の原本から。仮の行は置き換える）で作る。どちらも差を見せるだけで、`--write` で `plan.yaml` の `wbs` に書く。既存の行は消さない。段の意味の表は `schemas.md` の「詳細な WBS」。

**作業の前後関係を確かめて直す**（2026-12-20 オーナー指摘 110）。先に終わっていないと始められない作業を、全部のフェーズの行とフェーズをまたぐ行どうしで確かめる。前後関係は、人が行に書く先行（`after`。外すときは `not_after`）と、原本から導く先行で集める。導くのは文書のつながり（目録の `feeds`。システム要件定義書 → 外部 IF 一覧のように、前の工程の元の文書の行が客先の承認まで終わってから）・フェーズゲート（承認の行の後）・データ（実装の行。使うデータを作る機能が 1 つだけなら、その機能の実装の後）・行の中の作業の順（作成 → レビュー → 修正）。spec_check の W5 が破れをエラーに、同じ領域の中で後続が先行より上を警告にする。`uv run python tools/wbs_plan.py deps` で破れと直す案を見せ、`--write` で同じ親の中の並べ替えと日付の後ろへのずらしを書く（`from-design`・`from-requirements` の `--write` の後にも自動で回る）。`wbs_plan` が仮に置いた行は開始を遅らせて終わりを保ち、それでもフェーズに収まらないつながりだけ期間を詰める。人が書いた行は期間を保ってずらし、動かしたことを知らせる。大日程（`schedule`）・実績のある行は直さず知らせる。目的は直した後の WBS（原本と Excel）に前後関係の矛盾が無いことで、Excel に印や列は足さない。

**PJ 計画書の最初の頁は開発側の PJ の目標と達成基準**（2026-12-20）。原本は `plan.yaml` の `project_goals`（なぜこの目標かの文と、納期・範囲・品質・費用の観点ごとの目標・達成の基準・測り方・測る時）。発注元の業務の目的（`purpose`。RFP の写し）とは分けて置く。無いと spec_check が O1 のエラーにする。PJ 計画書の WBS は一番上の段の作業だけを出し、下の段は「WBS（DOC-P02 の Excel）を参照」と書く。

**関係者と会議体の詳細は Excel**（2026-12-20、オーナー指摘 101）。業務要件定義書（DOC-R01）の 2 章は体制図・関係図と要約の表（関係者は役割と決めること、会議体は名前・目的・頻度）だけ。部署・関心事・影響度などの一人ひとりの詳細はステークホルダー一覧（DOC-R12）、会議体の出る人・時期・ここで決めることなどは会議体一覧（DOC-R13）の Excel で管理する。原本は `stakeholders.yaml` のまま（Excel は生成物）。

**PJ 計画書の第 2 部「課題とリスク」は管理の仕方だけ**（2026-12-20、オーナー指摘 98）。個々の課題・リスクの一覧は載せず、課題管理簿・リスク管理簿（Excel。DOC-P12-DS・DOC-P13-DS）で管理すると書く。課題管理は 台帳・起票から完了までの流れ（図）・連携の場（会議体・エスカレーション）・完了の条件・見直し、リスク管理は 識別 → 評価（影響度 × 発生確率）→ 対応の方針（回避・低減・移転・受容）→ 監視 の流れ（図）・クローズの条件。発注元とのやり取りも Excel の台帳で行う（社内の管理の道具は書かない）。中身は `plan.yaml` の `management.issues`・`management.risks`（書かなければ既定の進め方）。

**PJ 計画書の第 4 部は PJ の運営**（2026-12-20）。品質管理・障害管理・エスカレーション（図: 体制図の並び〔左に発注元・右に開発側、上ほど決める人〕に、誰から誰へ上げるかを番号つきの矢印で重ね、判断の基準・上げるまでの時間を矢印の脇に）・運用保守・変更管理（変更の決め事と変更管理台帳）・コミュニケーション（決める場は会議体）・構成管理・文書管理（図: レビューの依頼の場所・`01.レビュー依頼中`→`02.レビュー指摘対応済み`→`03.レビュー完了` のフォルダ・完了の後は版数を上げる）の 8 節。原本は `plan.yaml` の `management`（形は `schemas.md` の「PJ の目標と運営」。依頼の場所とフォルダの名前は案件で変えられる）。記載事項の一覧は `templates/checklists/pj-management.yaml` で、スライドの網羅（`PM:`）と spec_check の O2 が使う。同じ部に決定の記録の要約（件数・分野ごと・影響の広い 5 件）が出て、全件は決定の記録（DOC-P14）の HTML と Excel（分野のプルダウン・フィルタ）。問合せを載せる章には「全量は問合せ一覧（DOC-P11）を参照」と出る。

**全体テスト計画書・総合テストの観点表・移行計画書は要件定義チームが作る**（2026-12-20）。テストは V 字で上流から作る: 要件定義で全体テスト計画（DOC-T01。HTML と PowerPoint）と総合テスト計画（方針と要件ごとの観点の数は全体テスト計画書の最後の章、観点の全件は総合テストの観点表 DOC-T02 の Excel と HTML。1 行 = 1 つの観点で、要件の ID でつなぐ）、基本設計で結合テスト仕様書、詳細設計で単体テスト仕様書（設計チーム）。全体テスト計画書は、全体方針・テストの段（単体・結合・総合・受入。要るときに運用テスト・移行リハーサル）と V 字の図・入る条件と出る条件（フェーズゲートとの関係）・環境とテストのデータ・道具と自動化（BDD のループの単体・API・E2E の層）・不具合の管理・品質の目標（数値は出典か「仮」）・日程（WBS の作業）・成果物。品質の目標は 3 つで決める（オーナー 2026-12-20 昼）: **障害の割合と密度**（障害の件数 ÷ 実行したテストケースの数を結合テスト・総合テストの段ごとに N% 以内、密度は障害の件数 ÷ 機能の数）、**テストの合格率**（目標 100%・最低ライン 95%。最低ライン以上でも業務に影響のある不合格が 1 件でもあれば不合格。業務に影響の無い不合格と見なす重要度を決める。フェーズゲートの判定の表が出る）、**非機能の品質**（画面の応答の時間・バッチの処理の時間・稼働率・計画停止・RTO・RPO。目標は非機能要件の値を引き、総合テストの観点表の行につなぐ。要件に無い指標は「要件に無い」と出る）。PJ 計画書の PJ の目標の表の下には、この要約と全体テスト計画書への参照の 1 文が付く。移行計画書（DOC-P03。HTML と PowerPoint）は、移行の方針（一括か段階か・並行稼働）と対象・移行の全体像の図・データ移行（移行元・件数・変換・クレンジング・検証）・移行リハーサル・切り替えのタイムラインの図（判断の時刻はひし形）・切り戻し・体制と連絡・リスク・移行の後の確かめ。原本は `04-plan/test-plan.yaml`（test-planner）と `04-plan/migration-plan.yaml`（migration-planner）、形は `schemas.md` の「全体テスト計画と移行計画」。記載事項の一覧は `templates/checklists/test-plan.yaml`（`TP:`）と `templates/checklists/migration-plan.yaml`（`MG:`。非機能要求グレード 2018 の移行性と突き合わせた）。PJ 計画がある案件では spec_check の Z1〜Z3 が、原本が無い・記載事項の空き・観点の無い要件を警告し、要件の承認（`--release req`）ではエラーにする。Z4 は品質の目標の中身（結合・総合の段の障害の割合の %・合格率の目標と最低ライン・業務に影響の無い重要度と重要度の表の食い違い・非機能の指標と要件のつながり）を見る

**移行の設計は設計チームが作る**（2026-12-20 オーナー指摘「設計の中に移行ツールの設計が入っていないかも」）。移行計画書（要件定義）の下に 3 つの文書を置き、ID でつなぐ。

| 文書 | 工程 | 形式 | 中身 | 移行計画書とのつながり |
|---|---|---|---|---|
| 移行設計書（DOC-D04） | 基本設計 | HTML と PowerPoint | 移行の方式・移すまとまりと件数の見込み・入れる先のエンティティ・変換と洗い替えのルール・コードの読み替え・移行ツールの構成の図（抽出・変換・投入・照合）・手順と移行リハーサルの回数・検証（件数と金額の突き合わせ）・切り戻し | 移行計画のデータの行（`MP-NN`）をまとまり（`MS-NN`）が受け持つ。方式と移行リハーサルの回数が違えば警告 |
| データ移行の対応表（DOC-D10） | 基本設計 | Excel と HTML | いまの表と項目 → 新しいエンティティと属性・変換のルール・既定値・対応しない項目の扱い | 移行設計書のまとまりとエンティティ定義（`EN-NNN`）につなぐ |
| 移行ツール設計書（DOC-D27） | 詳細設計 | Excel（1 ツール 1 ファイル。バッチ設計書の形） | 概要・入力・処理・出力・変換のルールと読み替え・エラーとやり直し・照合 | 移行設計書の移行ツール（`MIG-NN`）を広げる |

テストへの置き方: 移行リハーサル（本番と同じ手順を通す）は全体テスト計画書のテストの段の 1 つで、出る条件に件数と金額の差を書く。移行ツールのつなぎ（抽出から照合まで）は結合テスト仕様書の `kind: 移行` のシナリオにし、どの移行ツールもどれかのシナリオで通す。ツール単体のテストは単体テスト仕様に入れる。WBS は `wbs_plan.py from-design` で、基本設計に移行設計・データ移行の対応表、詳細設計に移行ツール設計書、実装に移行ツール、移行のフェーズに移行リハーサル（回ごと）の行が出る。spec_check の Z5 が、原本が無い・まとまりの無い移行計画のデータ・ツールの 4 つの役割の欠け・対応表の行き先も理由も無い行・移行ツールを通す結合テストが無い、を警告し、設計の承認（`--release spec`）ではエラーにする。知らない ID はいつもエラー

**システム要件定義書には想定の画面一覧が出る**（章「画面（想定）」）。原本は機能要件の `screens`（`SC-NN`・使う人・種類・端末・載る機能・状態は想定）。画面数（使う人ごと・端末ごと）の要約・図「使う人 → 画面 → 機能」・表が出る。設計の担当は SC の ID を引き継いで確定する。人が画面で使う機能がどの画面にも無ければ検査が警告する（V2）。

**画面は画面一覧に一本化し、共通の画面を点検表で足す**（2026-12-20）。機能要件の種類に「画面」は書かない（残っていれば検査 V3 が移し方を出す。移した行は `status: 削除` と `replaced_by` で残す）。機能要件の内訳は「機能要件 N 件: 機能・外部IF・データ・帳票。画面は想定 M（画面一覧）」と出る。画面は、業務の機能から起こした後に `templates/checklists/common-screens.yaml` の点検表（メニュー・検索と一覧・詳細の照会・マスタの一覧と保守・利用者と権限・通知・ログイン・操作の記録・取り込みの結果・パスワードの再設定）で足す。要らないものは `screens_excluded` に理由を書く（無い画面と理由の無い除外は V3 の警告）。

**アプリとして要る機能の抜けを、問合せ一覧に「提案」で出す**（2026-12-20 夕。オーナー指摘「パスワードを忘れた人どうするのか記載がない」）。業務の機能から起こした機能要件には、パスワードの再設定・変更・ロック・ログアウト・エラーの画面・同時に更新したときの扱い・一覧の出力・ヘルプなど、アプリとして要るのに業務に出てこない機能が抜ける。fr-analyst が段 3 で点検表 `templates/checklists/common-functions.yaml` と共通の画面の点検表で抜けを見る。

```bash
uv run python tools/common_check.py list      # 抜けと当てはまった理由・提案の状態
uv run python tools/common_check.py propose   # 未提案の抜けを問合せの候補（種類「提案」）に書く
uv run python tools/inquiries.py merge        # リードが INQ を振る
```

候補は「パスワードを忘れた人が設定し直すと決めてありますが、そのための画面が画面一覧にありません。…画面を用意する案でよいですか？（代案: 管理者が仮のパスワードを発行し、画面は作らない）」の形で、推す案・代案・当てはまった理由が付く。回答で採用したら機能要件・画面一覧（値は非機能要件）に足し、不採用なら `functions_excluded`（画面は `screens_excluded`）に理由と INQ の ID を書く。出した提案は二重に出ない。残りは検査の V3・V4 が警告する。点検表に無い案件特有の抜けは、担当がふだんどおり問合せの候補に書く。

**画面の遷移図が出る**（2026-12-20）。画面の `to`（遷移先）を書くと実線、書かない画面は種類から推した遷移が破線と「推定」で出る。左からログイン → メニュー → 検索と一覧 → 照会 → 登録・更新 の順。HTML は SVG（拡大できる）、スライドは図形（メニューごとに枚を分ける）、Excel は「画面の遷移」のシート。線は箱を横切らない。

**機能要件は業務単位で並ぶ**（2026-12-20）。HTML・スライド・Excel の機能要件の表は 業務 → 機能 → 処理概要 の順。業務は 機能 → 根拠の業務要件 → 業務 でたどる。複数の業務にまたがる機能は業務の欄に全部の業務を書き、HTML の業務の絞り込みと Excel の業務ごとの ● の列のどれで絞っても出る。

**システム要件定義書の Excel**（2026-12-20）。シートは 機能要件（業務単位・業務ごとの ● の列）・画面一覧・画面の遷移・状態（業務・対象・遷移元・遷移先・きっかけ・判断・条件・誰が・関わる機能。業務と対象のプルダウン）・出典と生成。状態の図は業務要件定義書に残し、その注記に「詳細は システム要件定義書（Excel）の状態のシート」と出る。関わる機能は遷移の `fn`、無ければ推したもの（「推定」）。

**文書の作り（オーナー方針 2026-12-20）**。自前の様式の文書（HTML・PowerPoint）は次の順に並ぶ。

| 順 | 頁 | 中身と元 |
|---|---|---|
| 1 | 表紙 | 文書の名前・版 |
| 2 | この文書について | 目的・概要・読む人・根拠の表し方を文で。元は目録（`docs/documents.yaml`）の各文書の `purpose`・`summary`・`readers` と、`project.yaml` の `inputs`（RFP などの入力の文書） |
| 3 | この文書の位置づけ | 成果物の関連の図でこの文書を太い枠にし、何を受けて作り、何を次へ渡すかを文で。元は目録の `phase`・`feeds`。線はこの文書に出入りするものだけにし（開いた列の箱は残す）、この文書とつながらないフェーズの列は畳み、縦書きの名前だけを細い列で出す（HTML の位置づけも同じ。成果物一覧の図は畳まず、全部の線を出す）。スライドで入らなければ箱の間を詰め、箱の多い列を 2〜4 列に分ける（見出しは 1 つ）。列の間は通る線の本数で詰め、フェーズの見出しは列の幅で折り返す（略さない）。それでも入らなければ、冒頭の文の相手を数で言い、図をこの文書と直接つながる箱だけにする（冒頭の文でそう断る）。横断の文書は列を全部畳む |
| 4 | 改版履歴 | 版・日付・変更の概要・承認者。元は `docs/00-project/revisions.yaml` と承認のタグ |
| 5 | 目次 | 章「1.」・節「1-1」・項「1-1-1」の 3 階層と頁（HTML は左の目次が同じ番号） |
| 6〜 | 本文 | 各枚の題の上に、その枚が属する目次の一番深い項目（番号と名前）を出す |

- **成果物の関連の図**は成果物一覧（`index.html` と `DOC-X01_成果物一覧.xlsx` のシート「関連図」と、矢印を表にした「関連の一覧」）にも出る。横軸がフェーズ、矢印が「内容を引き継ぐ」。関連は目録の各文書の `feeds`（`[{to: DOC-R02, what: 何を引き継ぐか}]`）に書き、図に出さない文書は `map: false`
- **改版履歴**は全部の成果物に出る（PowerPoint は目次の前の 1 枚、HTML は末尾、Excel はシート「改版履歴」、公的な様式は様式の改訂の欄、欄が無ければ末尾）。版と日付は承認のタグ（`req/vN`・`spec/vN`）から作り、変更の概要と承認者は `docs/00-project/revisions.yaml` に書く。タグを打つ前は「v(N+1)案」の行になる。`render.py --check` は版と日付を比べないので、タグを打っても作り直しを求めない
- **根拠の ID は文書の名前と場所で出す**。RFP は「RFP §1.3」、決定の記録・問合せ一覧などの一覧は「決定の記録 No.4」「問合せ一覧 No.27」（ID の番号。根拠の列のほか、決定・問合せの番号だけの列と文の後ろの札も同じ形）、他の成果物は「業務要件定義書 4 章」、同じ文書の中は PowerPoint なら「本書 p.12」、HTML なら節の番号とリンク。短い名前（「RFP」）が何を指すかは「この文書について」に書く
- **表だけ・図だけの枚を作らない**。スライドの対応表（`templates/slides/*.yaml`）の各節に `lead`（2〜4 文。この枚で何を言うか・どう読むか）、目録の各章に `lead`（1〜3 文）を書く。冒頭の文の無い表だけ・図だけの枚は `render_slides` の検査が警告し、目録に `purpose`・`readers`・`lead` が無いと spec_check が警告する（E1・E2。`feeds` の行き先が目録に無いと E3）
- 本文の枚の見出しが目次の項目と合わない・章の扉の題が目次と違う・目次の頁がずれている、は `render_slides` の検査で崩れ（致命）になる
- 業務要件定義書の第 7 部（決定の記録）も、PJ 計画書と同じく要約（分野ごとの件数と影響の広い決定）だけを出す。全件は決定の記録（DOC-P14）の Excel

**状態遷移図は条件分岐を描く**。遷移に `when`（条件）と `decision`（判断の問い）を書くと、判断のひし形と出口の条件が出る。開始は黒丸、終了は二重丸、戻りは破線。

業務要件の `problem` は文書では「課題」と出る（2026-12-20。項目名はそのまま）。

### 4.4 要件の承認

1. PM がドラフトの PR を読む。問合せ一覧（`deliverables/10-pm/` の Excel）を顧客に出し、用語の候補を確定する
2. 問合せがすべて回答済みか仮置きになり、検査が通ったら PR をマージする
3. PM が `docs/00-project/revisions.yaml` に、その版で何を変えたか（`summary`）と承認者（`approved_by`）を書く（全部の成果物の改版履歴になる）
4. Actions の `req-release` を、版の番号を入れて実行する。検査が通ればタグ `req/v1` が打たれる

```bash 案件のリポジトリ
uv run python tools/spec_check.py --release req   # タグを打てるかを手元で見る
gh workflow run req-release -f version=1          # 承認（タグは workflow だけが打つ）
gh run list --workflow req-release --limit 1      # 結果を見る
```

### 4.5 設計

`/pj` を起動し、範囲を「設計まで」にする。設計チームは承認した版（`req/vN`）しか読まない。

```claude 案件のリポジトリ
/pj --until design
```

| 出すもの | 場所 |
|---|---|
| 方式・確定した技術スタック | `docs/02-design/00-architecture/` |
| 機能・バッチ・画面・帳票・外部 IF・CRUD・モジュール | `docs/02-design/01-functions/`〜`05-modules/` |
| AI が読む設計書（エンティティ・API・画面・決定表） | `specs/design/main/` |
| シナリオ（Gherkin）と単体テスト仕様 | `specs/features/`・`specs/unit/` |
| インフラ設計（`infra-planner`。環境一覧・ネットワークと通信の許可・構成・権限と秘密情報と暗号・監視・バックアップ・デプロイの流れ・コストの見積） | `docs/02-design/07-infra/infra-design.yaml` → インフラ設計書 DOC-I02・環境一覧 DOC-I11・パラメータシート DOC-I12（`deliverables/60-infra/`） |

インフラ設計は**インフラの値を決める唯一の原本**。インフラのリポジトリの `infra-architect` はこれを写して `infra.yaml` と IaC にする（二重に設計しない）。設計の承認（`spec_check --release spec`）では、インフラ設計が無い・節が空（I2）、インフラ方針と環境が食い違う（I3）とエラーになる。

承認は `spec-release`（タグ `spec/vN`）。これで仕様書が凍結される。

**設計と実装を重ねる日程では、feature ごとに先に凍結してよい（部分の凍結）**。`spec-release` の入力 `features` に、レビューを済ませた feature を空白区切りで書く（空なら全部）。版は積み上げで、タグの本文の `features:` 行に凍結済みの feature が残る。実装のループは自分の feature が凍結済みの版しか読まず、無ければ止まる。

```bash 案件のリポジトリ
gh workflow run spec-release -f version=1 -f features="order shipment"   # 受注と出荷だけ先に凍結
gh workflow run spec-release -f version=2                                  # 残りを含めて全部を凍結
```

```bash 案件のリポジトリ
gh workflow run spec-release -f version=1
```

### 4.6 実装

Issue をひな形「実装のループ」で作り、ラベル `loop:run` を付ける。Actions が環境の用意（`env-engineer`：Dockerfile・`compose.yaml`）と、feature ごとのループ（テストを書く → 確定する → 実装する → レビュー）を回す。止まったときはラベル `loop:blocked` が付き、Issue に理由が書かれる。

手元で回すときは `/pj`（範囲: 実装まで）か `/build-loop {Issue 番号}`。

**デプロイのモード**（2026-12-20）: Issue のひな形の「デプロイ先」か `/build-loop --deploy`、無ければ `project.yaml` の `run.deploy`（既定 `local`）。

| モード | どこまで | 用意が要るもの |
|---|---|---|
| `local`（既定） | ローカルで実施まで（テストとエビデンス） | 無し |
| `poc` | Vercel + Neon の簡易デプロイまで | インフラのリポジトリの `/infra-team --env poc` で PoC の環境を作り、環境の記録が「反映済み」 |
| `aws` | AWS へのデプロイ | インフラのリポジトリの `/infra-team --env aws` で AWS の環境を作り、環境の記録が「反映済み」。`project.yaml` の `infra_repo` |

`poc`・`aws` は、環境の記録（`docs/00-project/environments.yaml`。**インフラのチームが反映と疎通の後に PR で書く**）を見るフェーズゲート（`tools/deploy_gate.py`）が、Skill の頭（ループに入る前）と Actions（`build-loop` の最初の step・`deploy` の `gate` の job と各 job の頭）の両方で止める。止まると、足りないもの（環境の記録が無い・状態が「反映済み」でない・URL や反映日が無い・Actions の変数が空 など）と「先にインフラのリポジトリで `/infra-team --env aws`」が出る。AI の判断で `local` に落として進めることはしない。

```bash 案件のリポジトリ
uv run python tools/deploy_gate.py check --target aws      # 用意ができているか（止まれば終了コード 1）
gh workflow run deploy -f target=poc                        # ループの後に人が起動する。疎通の後に成果物 deploy-evidence-poc（URL・アプリの版・インフラの版・応答）
uv run python tools/deploy_gate.py smoke --target poc --md  # 手元で疎通とエビデンス
```

`aws` の job は `deploy/aws.sh`（`release-engineer` が書く。中身は案件の技術スタックで決まる）を呼ぶ。無ければ止まる。

Actions のフェーズゲート（`--ci`）は道具も見る: `poc` は Node.js 22 以上と npx（Vercel CLI は `vercel@69.5.1` に固定して npx で呼ぶ。トークンは環境変数 `VERCEL_TOKEN` で渡し、`--token` は使わない）、`aws` は AWS CLI v2（runner の image に入っている前提。無ければ止まる）。Vercel CLI の版はインフラのリポジトリの `tool_check.py` と同じにし、汎用版のテストが突き合わせる。

```bash 案件のリポジトリ
gh issue create --template build-loop.md --title "実装: {feature の名前}"
gh issue edit {Issue 番号} --add-label loop:run    # Actions のループが動き出す
```

### 4.7 インフラ（インフラのリポジトリ）

インフラのリポジトリで `/infra-team` を実行する。最初に道具を確かめ、そのあと環境（PoC は Vercel + Neon / AWS）と上限を聞かれる。

**道具の確かめと用意**（2026-12-20。`tools/tool_check.py`）: 足りない道具は、何を・どこから・どう確かめて・どこへ入れるかを見せて承認を求めてくる。承認したものだけ、sudo を使わずに利用者の場所（コマンドは `~/.local/bin`）へ入れる。人がいない実行（ヘッドレス）と Actions では入れずに止まる／版だけを見る。認証（`aws configure sso`・`vercel login`・`neon login`・トークン）は設定しないので、手元で要るときは人が用意する。

| 道具 | 固定の版 | 使う環境 | 入れ方と確かめ方 | Actions |
|---|---|---|---|---|
| AWS CLI v2 | 2.44.0 | aws | 版つきの zip（`awscli-exe-linux-{x86_64,aarch64}-2.44.0.zip`）の PGP の署名を、汎用版に入れた公開鍵（指紋 `FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C`。鍵の期限は 2027-07-01）で確かめ、`./aws/install -i ~/.local/aws-cli -b ~/.local/bin` | runner の image に入っている（入れずに版だけ見る） |
| Terraform | 1.9.8（workflow の版と同じ） | 両方 | `SHA256SUMS` の PGP の署名（HashiCorp の鍵。指紋 `C874 011F 0AB4 0511 0D02 1055 3436 5D94 72D7 468F`）と checksum を確かめ、`~/.local/share/terraform/1.9.8/` | workflow の setup-terraform が入れる |
| Node.js | 22 以上 | poc | 入れない（人が nvm などで入れる）。Vercel CLI が 22 以上を求める | 見ない（インフラの workflow では使わない） |
| Vercel CLI（npm の `vercel`）・Neon CLI（npm の `neonctl`。`neon` の名前も入る） | 69.5.1・9.22.2 | poc | `~/.local/share/infra-tools/npm` に npm で版を固定して入れ、`npm audit signatures`（registry の署名）が通ってから `~/.local/bin` につなぐ | 見ない（インフラの workflow では使わない） |

```bash インフラのリポジトリ
python3 tools/tool_check.py check --env all            # 足りなければ終了コード 1
python3 tools/tool_check.py plan --env aws             # 何をどこへ入れるか
python3 tools/tool_check.py install --tool aws --yes   # 人が承認した後だけ
```

公式の手順（2026-12-20 に原文を curl で確かめた）: AWS CLI https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html ・ https://docs.aws.amazon.com/cli/latest/userguide/getting-started-version.html ／ Terraform の確かめ方 https://developer.hashicorp.com/well-architected-framework/operational-excellence/verify-hashicorp-binary ／ Vercel CLI https://vercel.com/docs/cli ・ https://vercel.com/docs/cli/global-options ／ Neon CLI https://neon.com/docs/reference/cli-install ／ npm の署名の確かめ https://docs.npmjs.com/cli/v11/commands/npm-audit ／ runner の image https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2604-Readme.md

人が読むインフラの設計書は、アプリのリポジトリの `deliverables/60-infra/`（設計チームが作る）。インフラのリポジトリには、plan のレビュー（PR）と実行・反映・疎通の記録（`docs/runs/`）だけが残る。

```bash インフラのリポジトリ
cd ~/{name}-infra
claude
```

```claude インフラのリポジトリ
/infra-team
```

| 環境 | AI が進めるところ | 人がやること |
|---|---|---|
| PoC（Vercel + Neon） | アプリのリポジトリのインフラ設計を写す → IaC → plan → レビュー → 反映 → 疎通の確認 → アプリのリポジトリの環境の記録を直す PR | PR を読んでマージする（両方のリポジトリ） |
| AWS | アプリのリポジトリのインフラ設計を写す → IaC → plan → レビュー → 承認待ちで止める（承認・反映の後に疎通と環境の記録の PR） | environment `production` で承認する。環境の記録の PR をマージする |

`terraform apply`・`terraform destroy`・`vercel --prod` は、手元では hooks が止める。反映は Actions だけが行う。IaC を何で書くかは GrowthNow の N41 で未決のため、Terraform を仮置きにしている。

## 5. 2 回目以降（改訂）

問合せの回答・議事録・上流の版の更新が来たら、`/pj` の入口で「改訂」を選び、回答のファイル（Excel）か議事録のパスを渡す。

1. 回答から決定の記録（`docs/00-project/decisions.yaml`、`DC-NNN`）を起こす
2. `tools/impact.py` で、変わった ID と影響する範囲を出す
3. 影響する範囲のチームだけを、要件 → 設計 → テスト → 実装 → インフラの順に回す

```claude 案件のリポジトリ
/pj --mode 改訂 --input {問合せの回答のファイル}.xlsx
```

影響の範囲は、手元でも出せる。

```bash 案件のリポジトリ
uv run python tools/impact.py --from req/v1           # 承認した版から何が変わり、どこに響くか
uv run python tools/impact.py --ids FN-012 --json     # 指定した ID から下流をたどる
```

「FN-012 の扱いはいつ誰が何を根拠に決めたか」は、FN-012 の `decided_by` → DC → DC の `basis`（問合せの回答）の順にたどれる。

## 6. PoC

要件定義の途中で画面の動きを見せたいときは、`/pj` の入口で「PoC」を選ぶ。`poc-builder` が、凍結していない仕様で一部の機能だけを `poc/` に作り、Vercel + Neon に出す（workflow `poc-deploy`）。

- 画面は Skill `frontend-design` に従って作る（決まりきった見た目を避ける）
- 顧客の反応は、要望と決定として要件に戻す
- `poc/` のコードを本体へ持ち上げるかは人が決める。そのまま本体には混ぜない

## 6.5 文書の壁打ち（`/doc-talk`）

成果物（`deliverables/` の HTML・Word・Excel・PowerPoint）を見ながら「ここをこう直したい」と話して直すときは、`/pj` の入口で「壁打ち」を選ぶか、`/doc-talk` を直接起動する。チームは編成しない（既定の上限は 60 分）。

```claude 案件のリポジトリ
/doc-talk DOC-R01
```

| 指摘の種類 | AI が直す場所 |
|---|---|
| 中身（何が正しいか） | 原本の YAML。人が決めたことは決定の記録（DC）に残す。迷っていること・発注元に聞くことは問合せの候補にする |
| 見せ方（図・表の体裁） | 目録 `docs/documents.yaml` の `figures`・`layout`、`docs/templates/templates.yaml`、`docs/lists.yaml` |
| 図の元が足りない（分岐が無い・箱の文字が長い） | 原本の YAML（業務の流れ `flow`・短い名前 `label`・AR の `kind`） |
| 生成器・様式の不具合（線が崩れる等） | **案件では直さない**（同期で消える）。`docs/00-project/harness-feedback.yaml` に汎用版への要望（HF）として残す |

- 1 件ごとに作り直し、前と後の画像を見せて OK をもらう。同じ箇所で 3 回往復したら、案を 2〜3 個の画像で並べて選ぶ
- 区切りでコミットし、ドラフトの PR に積む。PR の本文に直した指摘・決定・問合せの候補・汎用版への要望・Pages のプレビューの URL が載る

汎用版の担当は、案件から要望を集めて汎用版を直し、`/sync-projects` で戻す。

```bash 汎用版のリポジトリ
uv run python bin/collect_feedback.py           # 未対応の要望を案件ごとに並べる
uv run python bin/collect_feedback.py --all --json
```

## 6.6 手で直した文書・議事録・問合せの回答の取り込み（`/doc-import`）

人が PowerPoint・Excel（HTML・Word も）で直接直した文書は、そのままでは次の作り直しで消える（生成物は原本の YAML から毎回作り直すため）。直した文書を決まった置き場所に置き、`/doc-import` で直しを原本の YAML に戻してから全文書を作り直す。同じ項目を使う他の文書（HTML・Excel・別の文書のスライド）にも直しが出る。

```text 流れ
人が直した文書を deliverables/_incoming/ に置く（生成したときの名前のまま。例 DOC-R02_システム要件定義書.pptx）
  → /doc-import: 取り込みの案（文書の場所 → 原本の項目 → 前と後）を見せる
  → 人が承認（候補が複数の差は人が選ぶ。取り込めない差は原本か /doc-talk で直す）
  → 原本の YAML に書き戻す → render.py で全文書を作り直す → spec_check・render --check・visual_check
  → 置いた文書と案を deliverables/_incoming/done/{日時}/ に移す → コミット → ドラフトの PR
```

```claude 案件のリポジトリ
/doc-import
```

```bash 案件のリポジトリ（Skill の中で回すもの）
uv run python tools/doc_import.py --init        # 置き場所と説明（README）を作る
uv run python tools/doc_import.py               # 取り込みの案を out/doc-import/plan.md・plan.json に出す（原本は変えない）
uv run python tools/doc_import.py --apply       # 取り込める差を書き戻し、作り直し、done/ に移す
uv run python tools/doc_import.py --apply --plan out/doc-import/plan.json   # 候補を choose で選んだ案で書き戻す
```

| 差の種類 | 扱い |
|---|---|
| 取り込める差 | 直した文字を持つ原本の項目が 1 つに決まった。`--apply` で書き戻す |
| 候補が複数・食い違い | 同じ文字の項目が複数ある（名前と短い名前が同じ等）・同じ項目を 2 か所で違う値に直した。人が選ぶ |
| 取り込めない差 | 行・図形・枚を足した・消した、生成器が数えた数、複数の項目にまたがる直し、図の中の文字。原本の YAML を直すか `/doc-talk` で直す |

- どの項目に戻すかは、文字の一致に、同じ行・図形の ID と名前・表の列の見出し・その文書の元の YAML かを重ねて決める（生成器は「どの項目から作ったか」を記録していない）。人の呼び名・文の中の名前は、元の項目（役割・短い名前）に戻す。ID は書き換えない
- 書き戻しは値の文字の範囲だけを置き換える（コメント・並び・書き方は残る）。誰が直したかは原本には書かず、`done/{日時}/plan.md`（文書のプロパティの最終更新者か `--by`）と PR の本文に残す
- `_incoming/` は名前が `_` で始まるので Pages に出ない。render.py・visual_check も生成物として扱わない

**議事録と問合せの回答もここから取り込む**（2026-12-20）。人が置くものは全部 `deliverables/_incoming/` の下に揃え、`/doc-import` がフォルダの種類で振り分ける（直下は手で直した文書、`minutes/` は議事録〈.md・.txt・.docx・.pdf〉、`inquiries/` は客先が回答を書いて返した問合せ一覧の Excel、`review/` はレビュー指摘表）。要件定義の PR がマージされた後でも、置けば取り込める。

```text 流れ（議事録・問合せの回答）
議事録・回答の入った問合せ一覧の Excel を _incoming/minutes/・inquiries/ に置く
  → render.py --check（前の生成物が原本と合っていること）
  → tools/intake.py: 案（out/intake/plan.md）
      問合せの回答（INQ 番号で対応づける。回答・回答日・回答者・どこから）
      影響の候補（根拠あり。問合せの止まるもの・問合せを指す行・文が名指しした行。書き換えない）
      確かめた（変えない）（参照しているだけ・名前が出るだけ）
      新しい問合せの候補・決まったこと・宿題・入力の整理・知らせ（客先が足した行と列など）
  → 人が確かめる（plan.json の status を ok / skip、当てられない回答は inq に INQ 番号）
  → tools/intake.py --apply --plan out/intake/plan.json
      問合せ一覧の回答・決定の記録・課題管理簿・入力の整理・候補（merge で INQ）だけを書く。狙った値以外が変わっていないかを確かめる
      作り直しの前後を比べ、変わった生成物が「書いた原本を使う文書」だけか（理由の無い変化 0 件）を確かめる
  → 置いたものと案を _incoming/done/{日時}/{種類}/ に移す → 新しいブランチと PR（本文に取り込んだ件数・変わった問合せ・案のまま残したもの）
```

```bash 案件のリポジトリ（Skill の中で回すもの）
uv run python tools/intake.py --init            # 置き場所（minutes/・inquiries/）と説明（README）を作る
uv run python tools/intake.py                   # 取り込みの案を out/intake/plan.md・plan.json に出す（原本は変えない）
uv run python tools/intake.py --apply --plan out/intake/plan.json   # 人が確かめた案で書き、作り直し、done/ に移す
```

- 書き換えるのは影響の根拠を示せる項目だけ（オーナー 2026-12-20「何でもかんでも更新すればいいわけではない。あくまでも影響がある個所を更新」）。問合せの回答を受けて要件をどう直すかは、案の「影響の候補」を見て人・`/doc-talk`・担当のチームが決める
- 問合せ一覧の Excel には回答・回答日・回答者の列がある。客先が列や行を足していたら案の「知らせ」に出る（足した行は問合せの候補になる）
- 議事録は「日時: 」の行と「確認事項」「要望」「決定事項」「宿題」の見出しで分ける。見出しの無い発言は、問合せの番号か問いの名前（「…」）があれば回答として扱い、無ければ取り込まない
## 6.7 見積の単金・作業日数・算出（`/estimate`）

見積の費用を、規模（画面数・機能数・帳票数・外部 IF 数など）× 規模の単位あたりの日数 × 単金 で出し直すときは `/estimate` を起動する。チームは編成しない（既定の上限は 30 分）。

```claude 案件のリポジトリ
/estimate --mode 算出
```

| モード | すること |
|---|---|
| 単金の設定 | 役割ごとの単価（円・税抜）を聞いて入れる。単位は人月（1 人月 = 何人日かも持つ）か人日。人が決めた単価は決定の記録（DC）に残す |
| 作業日数の設定 | 作業の種類（フェーズ × 規模の単位）ごとの、1 単位あたりの日数を聞いて入れる。日数は WBS の L5（作成・内部レビュー・内部指摘の修正・客先レビュー・客先指摘の修正）に分けて持つ |
| 算出 | 画面一覧と機能要件から規模を数え直し、算出して内訳の表（作業の種類・フェーズ・役割・L5 ごと）を出す。前回の算出と、WBS ごとの工数の積み上げとの差を見せる |

- 原本は `docs/01-requirements/04-plan/estimate.yaml` の `scope_basis`（見積の前提）・`rates`（単金）・`work_days`（作業日数）・`calculated`（算出の結果）。形は `req-docs` の schemas.md「見積の算出」
- **見積の前提**: 何画面・何機能分の見積かを原本に持ち、PJ 計画書の見積の章に出す。「要件の承認の後に増える画面・機能は、会議体で認識を合わせたうえで変更管理台帳で管理する。前提の数を超える分は、追加の費用になる場合がある」の文も前提として持つ
- **単金は社内だけ**（オーナー指摘 2026-12-20・決定 96）: PJ 計画書（客先向け）の見積の章には、開発の金額（工程ごとの金額と合計）と前提だけを出す。人日・単金・作業日数・役割ごとの工数は出さない（人日と金額が並ぶと単金が割り出せる）。内訳と根拠は社内用の見積内訳（DOC-P90。PowerPoint。`deliverables/10-pm/_DOC-P90_見積内訳_社内用.pptx`）に出る。ファイル名が _ で始まるので Pages と成果物一覧には出ない（社内向けの `_trace.html` にだけ載る）。単金を書いた前提の文は `method.internal_notes` に置く
- **既定値は架空の目安**: `estimate.py init` が足す単金と作業日数（`templates/estimate/defaults.yaml`）は、過去の案件の実績ではない。案件の値に直してから金額として出す
- 算出は WBS ごとの工数（estimator の積み上げ）を書き換えない。差が大きいときは、規模に依らない作業（管理・稼働の後の支え）や規模の数え漏れを人と確かめる
- 検査: spec_check の K2（単金の無い役割）・K3（作業日数の無い作業の種類、WBS の L1・L5 と突き合わない）・K4（前提の規模と画面一覧・機能要件の件数の食い違い）・K5（客先向けの文書に単金が出ている）
- **確かめていないこと**: 客先向けの文の中に人月と金額が並んで書かれている場合（例「3 名・月 2 人月」と月額 2,400,000 円）は、単金の数そのものが無いので K5 では拾えない。原本の文を人が見る

```bash 案件のリポジトリ
uv run python tools/estimate.py rates                 # 単金の一覧（rates set SE 1300000 --basis DC-011 で設定）
uv run python tools/estimate.py days                  # 作業日数の一覧（days set 設計-画面 --step 作成=3 で設定）
uv run python tools/estimate.py sizes --update        # 見積の前提の規模を数え直す
uv run python tools/estimate.py calc                  # 算出（--write で結果を原本に残す）
uv run python tools/estimate.py diff                  # 前回の算出・WBS の積み上げとの差
```

### 今後: 過去の案件の実績から作業日数を引く（構想。未実装・未確認）

作業日数の標準を、過去の案件の実績で置き換える構想。今日の時点では作っていない。下はすべて素案で、動かして確かめていない。

- **実績の取り方**: WBS の L5 の行の予実（予定の開始・終了と実績の開始・終了の日付）から、作業ごとの実績の日数が取れる。L5 の行を見積の作業の種類（フェーズ × 規模の単位）と L5 の名前で突き合わせ、案件の規模（`scope_basis`）で割ると、1 単位あたりの実績の日数になる。実績の日付は暦の日数なので、人日にするには担当の人数（または工数の記録）が要る（どこから取るかは未決）
- **DB の表の形（素案）**:

| 表 | 主な列 |
|---|---|
| 案件 | 案件の ID・名前・業種・期間・稼働の日 |
| 作業の実績 | 案件の ID・作業の種類（フェーズ × 規模の単位）・L5 の名前・規模（単位と数）・予定の日数・実績の日数・役割・単金 |

- **Claude Code からの使い方（素案）**: Skill `/estimate` の作業日数の設定で、似た案件（業種・規模が近いもの）の 1 単位あたりの実績の日数を SQL で引き、中央値と幅を既定値の横に並べて人に選んでもらう。DB への接続は MCP か読み取り専用の CLI を想定（どちらにするかは未決）
- 未確認: 実績の日付から人日への直し方・案件をまたいで作業の種類の名前をそろえる方法・DB をどこに置くか

## 7. 汎用版を直したとき（`/sync-projects`）

汎用版のリポジトリで `/sync-projects` を実行する。トピック `growthnow-project` の付いたリポジトリが、版と遅れの表で並ぶ。当てるものを選ぶと、まず dry-run の結果が出て、よければ選んだリポジトリごとに同期の PR が出る。マージは人が行う。

| 案件の側のファイル | 同期での扱い |
|---|---|
| 配ったときのまま | 汎用版の新しい版で上書きする |
| 案件で書き換えている | 上書きせず、汎用版の版を `.harness/conflicts/` に置き、PR に衝突として挙げる。どちらにするかは人が決める |
| 汎用版で消えた（案件で変えていない） | 消す |
| 作るときに 1 度だけコピーしたもの（`CLAUDE.md`・`project.yaml`・`docs/`・`src/` など） | 触らない |

```claude 汎用版のリポジトリ
/sync-projects
```

```bash 汎用版のリポジトリ
uv run python bin/sync_projects.py --list
uv run python bin/sync_projects.py --repo SAS-Sasao/{name} --dry-run
```

### 7.1 依存が増えたとき（`pyproject.toml` は同期しない）

`pyproject.toml` は作るときに 1 度だけコピーするので、汎用版で依存が増えても同期では入らない。同期の PR を入れた後、案件のリポジトリで次を打つ。版は汎用版の `payload/pyproject.toml` と同じにする。

```bash 案件のリポジトリ
uv add --dev playwright==1.66.1 pymupdf==2.3 python-pptx==1.0.2
uv run playwright install chromium
```

同じく 1 度だけコピーする `docs/` のうち、新しく増えた設定（`docs/lists.yaml`・`docs/00-project/harness-feedback.yaml`）が案件に無ければ、汎用版の `payload/docs/` から写す。`docs/documents.yaml` は同期の対象なので写さなくてよい。

## 7.5 Skill の一覧

人が起動するのは「人が起動」の欄に ○ が付いたもの。それ以外は、チームのリードや担当が中で使う手順で、人が直接呼ぶことはふだん無い（呼んでも動く）。

**汎用版のリポジトリ**

| Skill | 人が起動 | 何をするか | 手順書の章 |
|---|---|---|---|
| `/new-project` | ○ | 汎用版から案件のリポジトリ（アプリ・インフラ）を作る。リポジトリ名・公開範囲・Pages などを Q&A で聞く | §3 |
| `/sync-projects` | ○ | 汎用版の更新を、選んだ案件のリポジトリへ PR で同期する | §7 |

**案件のリポジトリ（アプリ）**

| Skill | 人が起動 | 何をするか | 手順書の章 |
|---|---|---|---|
| `/pj` | ○ | 作業の入口。入口（初回・改訂・PoC・続き・壁打ち）・どこまで・環境・上限を Q&A で決め、チームの Skill を順に呼ぶ | §4 |
| `/doc-talk` | ○ | 文書の壁打ち。成果物を見ながら人と話して、原本・体裁・図の元を直す。生成器の不具合は汎用版への要望に残す | §6.5 |
| `/doc-import` | ○ | 取込の入口。`deliverables/_incoming/` に置いた手で直した文書・議事録・回答の入った問合せ一覧の Excel を原本の YAML に取り込み、全文書を作り直して PR に積む（マージの後でも） | §6.6 |
| `/estimate` | ○ | 見積の単金・作業日数を対話で設定し、規模 × 単位あたりの日数 × 単金 で費用を算出する（前回との差を見せる） | §6.7 |
| `/status` | ○ | 案件の状態（フェーズゲート・問合せ・未決・検査・ループ）を答える | — |
| `/req-team` | ○（ふだんは `/pj` から） | 要件定義チームを編成し、要件定義書一式を作る・直す。大規模ではシステム要件定義書をサブシステムごとに分ける（`--mode 分割`） | §4.2 |
| `/design-team` | ○（同上） | 設計チームを編成し、技術スタックの確定・基本設計の一覧と個別の設計書・結合テストのシナリオ・AI 用の設計書・単体テスト仕様を作る | §4.5 |
| `/env-setup` | ○（同上） | 確定した技術スタックから開発の環境（Docker・compose・devcontainer）を用意する | §4.6 |
| `/build-loop` | ○（同上） | 凍結した仕様の 1 つの feature について、テスト → 実装 → レビュー → エビデンスのループを回す。デプロイのモード（`local` 既定・`poc`・`aws`）。`poc`・`aws` は環境が用意されていなければフェーズゲートで止まる | §4.6 |
| `/poc` | ○（同上） | 一部の機能だけ先に作り、Vercel + Neon に出して画面の動きを見せる | §6 |
| `doc-render` | — | 原本の YAML を目録と様式に流し込み、`deliverables/` に HTML・PowerPoint・Excel（公的な様式は Word・Excel）を作る | §4.3 |
| `visual-check` | — | 人が読む形と画面を実際に描いて、見かけの崩れを確かめて直す（各チームが PR の前に使う） | §4.3 |
| `req-extract` | — | RFP・議事録などを読み、RFP 項目一覧と入力の整理表にする（req-elicitor） | — |
| `req-docs` | — | 要件定義書一式の YAML の形と書き方（要件定義チームの担当） | — |
| `design-docs` | — | 基本設計の原本（一覧と個別の設計書・結合テストの元）と詳細の YAML の形と書き方（設計チームの担当） | — |
| `spec-gen` | — | AI 用の設計書（Gherkin）の書き方（spec-writer） | — |
| `test-plan` | — | 単体テスト仕様の書き方と網羅の条件（test-designer） | — |
| `review` | — | 観点を分けた AI のレビューの採点の形（各レビュアー） | — |

**案件のリポジトリ（インフラ）**

| Skill | 人が起動 | 何をするか | 手順書の章 |
|---|---|---|---|
| `/infra-team` | ○ | インフラのチームを編成し、アプリのリポジトリのインフラ設計を写して IaC を書き、plan をレビューする。PoC は反映まで、AWS は承認待ちまで。反映と疎通の後にアプリのリポジトリの環境の記録を直す PR | §4.7 |

## 8. 困ったとき

| 症状 | 対処 |
|---|---|
| 文書の表が見づらい・Word や Excel の見た目が崩れている | `uv run python tools/visual_check.py` の PNG（`.claude/state/visual/`）を見る。原本の YAML か、目録の `layout:`（列幅・向き・折り返し）で直して作り直す。生成器そのものの不具合は汎用版に PR を出す |
| 図が出ない・図が箱を並べただけになる | 図の元の項目（業務の手順の順序と担当・連携の向き・期間など）が YAML に足りない。`doc-visualizer` の指摘を見て、書いた担当に直させる |
| Pages に文書が出ない | workflow `docs-pages` の実行を見る（`gh run list --workflow docs-pages.yml`）。workflow が main に入っているか、リポジトリの設定で Pages が「GitHub Actions」になっているかを確かめる |
| 時間切れで止まった | 実行の記録に段が残る。`/pj` の入口で「続き」を選ぶ。ヘッドレスで回していたなら、下の「時間切れからの再開」 |
| `settings.json の許可を無視する` と出る | フォルダを信頼していない。対話の `claude` を 1 回起動して信頼する（§2.1） |
| hooks に止められた | 止めた理由がメッセージに出る。担当ごとに書いてよい場所は `.claude/hooks/policy.json` |
| 検査（spec-check）のエラー | 表の「検査」の記号を見る。R = 要件のつながり、M = meta と置き場所、C = 決定の記録、T = 用語、G = Gherkin、U = 単体テスト仕様、O = PJ の目標と運営 |
| ループが `loop:blocked` で止まった | Issue のコメントの理由を読み、仕様の誤りなら設計に戻す（仕様は実装の側で直さない） |

### 時間切れからの再開（ヘッドレス）

セッション ID は、実行の記録（`docs/00-project/runs/`）か、`~/.claude/projects/` の下のファイル名で分かる。

```bash 案件のリポジトリ
timeout 10800 claude -p --resume {セッション ID} "前の実行は上限で止まった。続きから再開する" \
  --permission-mode acceptEdits --max-turns 400
```

## 9. 確かめていないこと

- GitHub を実際に使う経路（`/new-project` でリポジトリを作る・`/sync-projects` で PR を出す）は、手元の偽のリポジトリでしか試していない
- Agent Teams でチームメイトとして動かしたとき、hooks の入力に `agent_type` が入るか
- Actions の `build-loop`・`poc-deploy`・`infra-plan`・`infra-apply` は一度も動かしていない
- Terraform は手元に無く、`fmt`・`validate` を回していない。プロバイダの版と、Neon の公式プロバイダがあるかも確かめていない
- Mac の手元で Office を使った画像化（`tools/office_export.py` は Windows の Office を WSL から動かす形だけ。Mac では LibreOffice で描く）
- 本物の Word・Excel の画像化は、試しの Word 1 つ・Excel 1 つでだけ確かめた
- workflow `visual-check`（LibreOffice を apt で入れて画像を残す）を GitHub の上で動かすこと
- 技術のアイコン（AWS Architecture Icons・Simple Icons）の使用条件を、配る形（汎用版から案件へ写す）に当てはめてよいか
- 文書の様式（`docs/documents.yaml`）と IPA などの原典との照合
- `spec-release` の部分の凍結を GitHub の上で動かすこと（手元の仮のリポジトリでタグの積み上げだけ試した）。部分の凍結のときに `--release spec` が凍結しない feature の分で落ちないか
- 状態遷移の判断のひし形・想定の画面一覧・縦の全体業務フローは、試しの案件と見本でしか描いていない
- インフラ方針書・インフラ設計書・環境一覧・パラメータシートは、試しの案件の写しに架空の値を入れて描いただけ（LibreOffice と Chromium で見た。本物の PowerPoint・Excel では見ていない）。インフラのリポジトリがインフラ設計を写す手順と、環境の記録を直す PR を出す手順は動かしていない
- 道具の用意（`tool_check.py install`）は、手元の仮の HOME（WSL の Ubuntu・x86_64）で 4 つとも入れて署名と版を確かめた。arm64・Mac・本物の HOME では試していない。Actions の `check --ci` は GitHub の上で動かしていない（setup-terraform の wrapper の出力で版を読めるかは未確認）
- 実装チームのデプロイ（workflow `deploy`・`build-loop` のフェーズゲートの step）は GitHub の上で動かしていない。Vercel・AWS への実際のデプロイと、`deploy/aws.sh` の中身は未確認。フェーズゲートはインフラのリポジトリの状態を直接は見ない（環境の記録だけを見る）
- PJ の目標と運営（`project_goals`・`management`）は、試しの案件の写しに架空の値を入れて描いただけ。試しの案件そのものの値はまだ無い（O1 のエラーになる）。エスカレーションと文書管理の図は LibreOffice と Chromium で見た（本物の PowerPoint では見ていない）
- 全体テスト計画・総合テストの観点・移行計画（`test-plan.yaml`・`migration-plan.yaml`）は、試しの案件の写しに架空の値を入れて描いただけ。試しの案件そのものの値はまだ無い（要件の承認では Z1・Z3 のエラーになる）。V 字・移行の全体像・切り替えのタイムラインの図は LibreOffice と Chromium で見た（本物の PowerPoint では見ていない）。テストの記載事項の一覧は共通フレーム 2013・ISO/IEC/IEEE 29119-3 と照合していない。品質の目標の数値の目安は持たない（案件で出典を書くか「仮」にする）
- 見積の算出（`/estimate`・`tools/estimate.py`）は試しの案件の写しでだけ回した。Skill を人と対話で回したことは無い。作業日数の既定値は架空の目安で、実績と比べていない。WBS の L5 の行との突き合わせ（K3）は、L5 の行を持つ WBS の原本でまだ確かめていない
