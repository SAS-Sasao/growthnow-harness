---
name: usage-report
description: AI のチームが使ったトークンと費用を記録に足し、頁（期間の合計・日ごと・回からの掘り下げ・作業の種類・注意）を作って PR を出す。「利用量」「費用」「トークン」「いくら掛かった」「usage」と言われたときに使う。
argument-hint: "[--stream ヘッドレス実行の stream-json ...]"
disable-model-invocation: true
---

# AI の利用量と費用の記録と頁

引数: `$ARGUMENTS`

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 1. 集めるもの・集めないもの

| 集める（`docs/00-project/usage/{開始の日時}-{ハッシュ}.jsonl`。呼び出し 1 回 = 1 行） | 集めない |
|---|---|
| トークン数（入力・出力・キャッシュの作成・読み）・応答の回数・時間・開始の時刻 | 会話の中身・指示の文・担当の返事 |
| 担当・チーム・段の名前（`.claude/agents/`・`.claude/skills/` の定義にある名前だけ）・作業の種類・モデル名 | ファイルのパス・ファイル名・コマンド |
| セッションを区別するハッシュ | 個人の名前・メールアドレス・利用者名 |
| 会話の読み直し・始まりの前置き・知らせで起きた回数・保持時間の比べ（どれも量と回数だけ。対話の記録の分） | 知らせの文・道具の結果 |

- 作業の種類は、担当の定義と指示の札から分ける（作成・指摘の直し・レビュー・統括・検査の直し）。分けられないものは「不明」
- リードの分は、1 時間 × 作業の分け方 × モデル ごとに 1 行
- 読み直し = 前に持っていた文脈の半分以上を書き直した応答（1 万トークン未満の会話と、圧縮の直後は数えない）。知らせで起きた回数 = 回を終えて待っていた会話が、知らせで次の回を始めた数
- 保持時間: 頁の「保持時間の選び方」で安い方を見て、`.claude/settings.json` の `promptCacheTtl`（本体）と `subagentPromptCacheTtl`（担当など）に `5m` か `1h` を書く。Claude Code 2.1.242 以降の設定（[公式の説明](https://code.claude.com/docs/en/prompt-caching)、2027-01-02 に確かめた）。この道具は設定を書き換えない
- 費用は記録に持たない。頁を作るときに `templates/usage/pricing.yaml`（出典と確かめた日つき）の単価で換算する。**定価の換算で、請求額ではない**。単価の無いモデルは合計に入れない（値を推して書かない）

## 2. 手順

1. ブランチ `usage/{YYYY-MM-DD}` を切る（もうあればそれを使う）。作業中の他の変更は混ぜない
2. 集める
   ```bash
   uv run python tools/usage_report.py collect
   ```
   - この PC の、このリポジトリ（と git worktree）の対話の記録（`~/.claude/projects/`）を読む。同じ呼び出しは 2 度足さない
   - ヘッドレス実行で対話の記録が残っていないものは `--stream <stream-json のファイル>` で取り込む（出力の担当ごとの内訳は目安になる。合計は一致する）
   - **`--stream` を付けると、対話の記録は読まない**。引数に `--stream` があるときは、上の `collect`（`--stream` なし）も回す（順はどちらでもよい。同じ回は対話の記録が優先される）
   - 「読めない」「飛ばした」の行が出たら、内容を人に見せる
3. 頁を作る
   ```bash
   uv run python tools/usage_report.py build
   ```
4. 記録と頁だけをコミットしてドラフトの PR を出す（マージは人）
   ```bash
   git add docs/00-project/usage
   git commit -m "docs: AI の利用量の記録と頁を足す"
   git push origin usage/{YYYY-MM-DD}
   uv run python tools/gh_rest.py pr-create --draft --title "docs: AI の利用量の記録と頁を足す" --body-file <本文のファイル>
   ```
   - PR の本文: 期間・回数・定価の換算の合計・単価の無いモデル・**確かめていないこと**
   - ドラフトのままではマージできない。人が読んでから GitHub の PR の画面で「Ready for review」を押し、マージする（ドラフトを外す口は GitHub の REST に無い）（この手順を PR の URL と一緒に伝える。ドラフトにするのは、main に入ると費用が Pages に出るので、読む前にマージされないようにするため）
   - 頁（`index.html`）がほかの PR と衝突したら、記録はどちらも残し、`build` で作り直す
5. 見るのは手元なら `docs/00-project/usage/index.html`。main にマージすると workflow `docs-pages` が Pages の `usage/` に出す

**Pages は誰でも開けることがある**。発注元に費用を見せたくないときは、人がリポジトリの変数を立てる（`gh variable set USAGE_PAGES --body off`）。

## 3. Actions で回した分

実装チーム（workflow `build-loop`）など、Actions で回した分は自動では足されない。足すには、claude を動かす step の後で、同じ runner の上で次を回し、記録のファイルをループの PR のブランチにコミットする step を足す（workflow は人が直す）。

```bash
uv run python tools/usage_report.py collect
```

runner の上で対話の記録が `~/.claude/projects/` に残ることは確かめていない。

## しないこと

- 記録の `.jsonl` を手で書き換える・行を足す
- 対話の記録（`~/.claude/projects/`）を読んで内容を会話や文書に写す・消す
- 単価を推して書く
