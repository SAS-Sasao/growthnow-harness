---
name: doc-import
description: 取込の入口。deliverables/_incoming/ に置いたものを種類で振り分けて原本の YAML に取り込み、全文書を作り直して PR に積む。直下は手で直した文書（PowerPoint・Excel・HTML・Word）、minutes/ は議事録、inquiries/ は客先が回答を書いて返した問合せ一覧の Excel、wbs/ は直した WBS の Excel。要件定義の PR がマージされた後でも使える。「手で直した」「パワポを直したので反映して」「Excel を直した」「直した文書を取り込んで」「WBS の Excel を直した」「議事録を取り込んで」「問合せの回答が返ってきた」「_incoming に置いた」と言われたときに使う。
argument-hint: "[置いた文書のパス …] [--by 直した人]"
disable-model-invocation: true
---

# 取込（手で直した文書・議事録・問合せの回答）

人が置くものは全部 `deliverables/_incoming/` の下に揃え、フォルダの種類で振り分ける。どれも「置く → 案（plan.md）→ 人が確かめる → `--apply` → 全文書の作り直し → 新しいブランチと PR」の流れ。要件定義の PR がマージされた後でも、置けばいつでも取り込める。

| 置き場所 | 置くもの | 道具 | 手順 |
|---|---|---|---|
| `_incoming/`（直下） | 手で直した文書 | `tools/doc_import.py` | 下の 1〜4 |
| `_incoming/minutes/` | 議事録（.md・.txt・.docx・.pdf） | `tools/intake.py` | 下の「議事録と問合せの回答」 |
| `_incoming/inquiries/` | 客先が回答を書いて返した問合せ一覧の Excel | `tools/intake.py` | 同上 |
| `_incoming/wbs/` | 状況・日付・実績・担当者を直し、行を足し引きした WBS の Excel（DOC-P02。1 つだけ） | `uv run python tools/wbs_sync.py` → `--apply`（衝突は `--choose`・`--prefer`） | 案を見せ、衝突（Excel と原本の両方が直した欄）は人に選ばせる。Excel で消した行は `--apply` では消さない。案の「消した行」を人に見せ、消すと確かめたときだけ `--apply --apply-deletes`（実績のある行は消えない）。「確かめの値が無い」で止まったら人に伝える（`--accept-unverified-base` は、前の版で作った Excel だと人が確かめたときだけ）。`--apply` の後は `tools/wbs_plan.py deps` で作業の前後関係を確かめ、`tools/render.py` で作り直す |
| `_incoming/review/` | 客先のレビュー指摘表（成果物ごとの台帳。共有の場から落とした xlsx） | `uv run python tools/review_sheet.py check` → `import` → `import --apply` | 手順は `references/review-sheet.md` |

取り込んだものは `_incoming/done/{日時}/`（議事録・問合せの回答・WBS・レビュー指摘表は `done/{日時}/{種類}/`。日時は `%Y%m%d-%H%M%S`）に、案と一緒に移る（誰が何を入れたかの記録）。案は `out/doc-import/`・`out/intake/`・`out/intake/review/` に出る。

**影響があるところだけを直す**（オーナー 2026-12-20「取込際に成果物を横断して確認してほしいものの、何でもかんでも更新すればいいわけではない。あくまでも影響がある個所を更新」）。確かめるのは全成果物を横断して行うが、書き換えるのは影響の根拠（どの直し・回答・発言 → どの項目、つながりの種類）を示せる項目だけ。関係しそうなだけのものは「確かめた（変えない）」に分けて出し、書き換えない。

## 始める前に（必ず）

`.claude/rules/git-start.md` の手順で main の最新を取り込む。`git fetch origin` → 作業中の変更が無ければ main は `git pull --ff-only`。作業のブランチは最新の `origin/main` から切り、作業中のブランチで続けるなら `origin/main` を取り込んでから始める。

## 手で直した文書

人は生成物（`deliverables/`）を PowerPoint・Excel で直すが、生成物は原本の YAML から毎回作り直すので、そのままでは次の作り直しで消える。あなたは**直しを原本の YAML に戻す**係。中身の判断（その直しが正しいか）はしない。直した人の文字をそのまま原本に移し、移せないものを人に返す。

引数: `$ARGUMENTS`

## 0. 置き場所

```
deliverables/_incoming/          人が直した文書を置く（生成したときの名前のまま。例 DOC-R02_システム要件定義書.pptx）。下のフォルダは見ない
deliverables/_incoming/done/{日時}/   取り込んだ文書と取り込みの案（誰が何を直したかの記録）
```

- 名前が `_` で始まるので Pages に出ない。render.py は生成物として扱わない（消さない・`--check` で比べない）。visual_check も見ない
- 置き場所が無ければ `uv run python tools/doc_import.py --init` で作る（`minutes/`・`inquiries/`・`wbs/` も作る）
- 取り込めるのは `.pptx`・`.xlsx`・`.html`・`.docx`。ファイル名の先頭の成果物 ID で、どの文書かを決める

## 1. 取り込みの案を作って見せる

1. ブランチ: main なら `import/{YYYY-MM-DD}-{要旨}` を切る。フェーズゲートの前のドラフトの PR のブランチならそのまま使う
2. `uv run python tools/doc_import.py`（引数の文書だけなら `tools/doc_import.py <パス>`。直した人が文書のプロパティに無ければ `--by 名前`）
3. `out/doc-import/plan.md` を読み、人に次の 3 つに分けて示す
   - **取り込める差**: 文書のどこを・どの原本の項目を・どの値からどの値へ
   - **候補が複数／食い違い**: 同じ文字を持つ項目が複数ある（例: 名前と短い名前が同じ文字）・同じ項目を別の場所で違う値に直した。候補を番号で示し、人に選んでもらう
   - **取り込めない差**: 行・図形・枚を足した・消した、生成器が数えた数（「機能 12 件」）、複数の項目にまたがる直し、図の中の文字。**原本の YAML を直接直す**か、文書の壁打ち（`/doc-talk`）で直すかを人に聞く
4. 案に「注意: この文書を作った後に原本が変わった」があれば、置いた文書が古い。その分の差は「元に戻す」案として出るので、人に確かめてから外す（plan.json のその差の `status` を `skip` にする）

## 2. 承認されたら書き戻して作り直す

- 取り込める差だけでよい: `uv run python tools/doc_import.py --apply`
- 候補を選んだ・外した: `out/doc-import/plan.json` の該当の差に `"choose": 候補の番号`（0 から）を書くか `status` を `skip` にして、`uv run python tools/doc_import.py --apply --plan out/doc-import/plan.json`

`--apply` は、原本の YAML の該当の値の文字の範囲だけを置き換える（コメント・並び・他の行の書き方は変えない。書いた後に読み直し、狙った項目だけが変わったことを確かめる。確かめられなければ書かない）。続けて `render.py` で全文書を作り直し、置いた文書と案を `done/{日時}/` に移す。

## 3. 確かめる

1. `uv run python tools/spec_check.py`（エラー 0。取り込みで増えたエラーは、人に見せてから原本を直す）
2. `uv run python tools/render.py --check`（生成物が原本と合う）
3. `uv run python tools/visual_check.py --files <作り直した文書>`（致命 0。崩れは原本か `layout:` で直す）
4. 作り直した文書に直しが出ていることを、HTML・Excel・PowerPoint で 1 か所ずつ見る（同じ項目を使う他の文書にも出る）

## 4. コミットと PR

`git add docs deliverables` → `git commit`（`docs: 手で直した {文書の名前} を原本に取り込む`）→ `git push origin <ブランチ>` → ドラフトの PR が無ければ `gh pr create --draft`。

PR の本文: 取り込んだ文書・**直した人**（案の「直した人」）・取り込んだ差（文書の場所 → 原本の項目 → 前と後）・人が選んだ候補・取り込めなかった差とその扱い・Pages のプレビューの URL（`pr/{番号}/`）・確かめていないこと。`done/{日時}/plan.md` を指す。

## 議事録と問合せの回答

いまは議事録・問合せの回答は要件定義チームの最初（`/pj` の Q4 → req-extract）でしか読めない。その後に届いたものはここで取り込む。

1. ブランチ: main なら `intake/{YYYY-MM-DD}-{要旨}` を切る。先に `uv run python tools/render.py --check`（前の生成物が原本と合っていないと、作り直しの比べ方が崩れる）
2. `uv run python tools/intake.py` → `out/intake/plan.md` を読み、人に次を分けて示す
   - **問合せの回答**: 問合せ（INQ 番号で対応づける）・回答・回答日・回答者・どこから（Excel の何行目／議事録の何行目）。前の回答と違うものは「確かめる」（`confirm`）、どの問合せか決まらない発言は「当てられない」（`unmatched`）
   - **影響の候補（根拠あり）**: 問合せの止まるもの（blocks）に入っている行・inquiry/question などで問合せを指す行・文が ID で名指しした行。**原本の項目は書き換えない**。見直すのは人か `/doc-talk` か担当のチーム（回答を受けて足す・直すときは、その行の `inquiry` に INQ を書き、決めたことは決定の記録へ）
   - **確かめた（変えない）**: 影響の候補を参照しているだけの行・名前が文に出るだけの行
   - **問合せの候補**（`C-TK-NN`）: 回答の中の新しい問い・客先が Excel に足した行・議事録の要望。`--apply` で inquiries merge に流し INQ を振る
   - **議事録の決まったこと**（決定の記録 `decisions.yaml` に足す）・**宿題・課題**（課題管理簿の元 `risks.yaml` の課題に足す。担当・期限は「担当: 」「期限: 」の書き方から読む）・**入力の整理**（`intake.yaml` に発言とファイルの何行目かを残す。RFP 対応表の「入力の整理」）
   - **知らせ**: 客先が足した列・行、問合せ一覧に無い番号、回答日の空き、会議体の一覧に当たらない議事録
3. 人の確かめ: 書かない行は `out/intake/plan.json` のその行の `status` を `skip` に、当てられない回答は `inq` に INQ 番号を書いて `status` を `ok` に、確かめた回答は `status` を `ok` に。40 字を超える課題の文には `label`（20 字まで）を足す
4. `uv run python tools/intake.py --apply --plan out/intake/plan.json`
   - 書くのは問合せ一覧の回答した行の `answer`（`source`・`text`・`answered_on`・`by`）と `status`（回答済）、決定・課題・入力の整理・候補の行の追加だけ。書いた後に読み直し、狙った項目以外が変わっていないことを確かめる（確かめられなければ書かない）
   - 作り直しの前後で生成物を比べ、「変わった生成物」と「理由の無い変化」（書いた原本を使わない文書の変化）を数える。理由の無い変化が 1 件でもあれば終了コード 1。人に見せて原因を確かめる
   - 回答で範囲か費用が変わるもの・議事録の要望で合意した範囲の外のものは、人に確かめて、問合せの行に `scope_change: true` を足し、`uv run python tools/change_log.py draft --apply` で変更管理台帳の起票の案を足す（影響と判断は人が書く）
5. 確かめと PR は下の 3・4 と同じ。PR の本文は `done/{日時}/plan.md` の「PR の本文の材料」（取り込んだもの・回答を入れた問合せ・新しい候補・案のまま残したもの〈影響の候補・確かめる回答〉）と「作り直しの確かめ」を写す

- 議事録の書き方: 「日時: 2027-06-04」の行と、「確認事項」「要望」「決定事項」「宿題」の見出しがあれば分け方が決まる。見出しの無い発言は、問合せの番号（INQ-NNN）か問いの名前（「…」）があれば回答とみなし、無ければ「分けなかった発言」に出す（取り込まない）
- 議事録の原文は `done/{日時}/minutes/` に残り、入力の整理の出典がそこを指す。取り込んだ原文は done/ に Git で残す（D-17 の例外。オーナー確認済み 12-20。客先の文書が入るので公開範囲に注意）

## しないこと

- 生成物（`deliverables/` の `_` の付かないフォルダ）を手で直してコミットする（次の作り直しで消える）
- 候補が複数の差を、人に聞かずに選ぶ
- 取り込めない差を、推して原本に書く（人が決めるか、`/doc-talk` で話して直す）
- 直しの中身の正しさを判断して値を変える（直した人の文字をそのまま移す）
- 問合せの回答・議事録を受けて、根拠を示せない項目まで書き換える（影響の候補として出し、直すのは人・/doc-talk・担当のチーム）
- `tools/`・`templates/`・`.claude/` を案件の中で直す（取り込みの仕組みの不具合は `docs/00-project/harness-feedback.yaml` に要望として残す）
