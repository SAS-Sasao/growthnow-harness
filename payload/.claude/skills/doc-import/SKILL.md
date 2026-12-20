---
name: doc-import
description: 人が手で直した文書（deliverables/ の PowerPoint・Excel・HTML・Word）の直しを、原本の YAML に取り込んで全文書を作り直し、PR に積む（取込モード）。「手で直した」「パワポを直したので反映して」「Excel を直した」「直した文書を取り込んで」「_incoming に置いた」と言われたときに使う。
argument-hint: "[置いた文書のパス …] [--by 直した人]"
disable-model-invocation: true
---

# 手で直した文書の取り込み

人は生成物（`deliverables/`）を PowerPoint・Excel で直すが、生成物は原本の YAML から毎回作り直すので、そのままでは次の作り直しで消える。あなたは**直しを原本の YAML に戻す**係。中身の判断（その直しが正しいか）はしない。直した人の文字をそのまま原本に移し、移せないものを人に返す。

引数: `$ARGUMENTS`

## 0. 置き場所

```
deliverables/_incoming/          人が直した文書を置く（生成したときの名前のまま。例 DOC-R02_システム要件定義書.pptx）
deliverables/_incoming/done/{日時}/   取り込んだ文書と取り込みの案（誰が何を直したかの記録）
```

- 名前が `_` で始まるので Pages に出ない。render.py は生成物として扱わない（消さない・`--check` で比べない）。visual_check も見ない
- 置き場所が無ければ `uv run python tools/doc_import.py --init` で作る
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

## しないこと

- 生成物（`deliverables/` の `_` の付かないフォルダ）を手で直してコミットする（次の作り直しで消える）
- 候補が複数の差を、人に聞かずに選ぶ
- 取り込めない差を、推して原本に書く（人が決めるか、`/doc-talk` で話して直す）
- 直しの中身の正しさを判断して値を変える（直した人の文字をそのまま移す）
- `tools/`・`templates/`・`.claude/` を案件の中で直す（取り込みの仕組みの不具合は `docs/00-project/harness-feedback.yaml` に要望として残す）
