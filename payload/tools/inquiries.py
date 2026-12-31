#!/usr/bin/env python3
"""inquiries — 問合せ一覧の採番と、問合せ・未決とそれを指す行の対応をそろえる（リードが段の終わりに回す）。

  python tools/inquiries.py merge   # 担当の候補（shared/candidates/*.yaml の C-XX-NN）に INQ-NNN を振って問合せ一覧に足す
  python tools/inquiries.py link    # 問合せ・未決の blocks と、行の inquiry・question を両方向にそろえる（足すだけ。消さない）
  python tools/inquiries.py merge --dry-run
  python tools/inquiries.py triage  # 回答の要る時期（needed_by）・回答する側（answer_by）の初期値の案を表で出す（--apply で書いていない行にだけ書く）

merge でしていること:
  1. docs/01-requirements/shared/candidates/*.yaml の items（id は C-{担当の略}-NN）を、ファイル名・id の順に読む
  2. 問合せ一覧の最大の番号の次から INQ-NNN を振り、shared/inquiries.yaml の末尾に足す（状態は下書き）
  3. docs/・specs/ の YAML と Gherkin の中の C-XX-NN を、振った INQ-NNN に置き換える
  4. 取り込んだ候補のファイルを消す
link は、原本の書き方（1 行の {…} か、複数行か）を崩さないよう、行単位で足す。
triage は、答えがまだの問合せに振り分けの初期値を出す（backlog 136・137）。決めるのは人で、書いた値は上書きしない。
  needed_by（提案 / 要件定義 / 設計）: 工数や要件が変わりうる（段が要件・見積もり、種類が矛盾・抜け）なら要件定義まで、ほかは設計まで。
    提案までに要る重大な未決かは機械で判定しないので、人が「提案」に直す
  answer_by（内部 / 顧客）: 初めは顧客。開発側の中で答えられるものを人が「内部」にする（問合せ一覧の Excel がシートに分かれる）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
import zipfile
import id_shapes

import source_yaml as yaml

import naming
import spec_check

INQ_FILE = "docs/01-requirements/shared/inquiries.yaml"
CAND_DIR = "docs/01-requirements/shared/candidates"
CAND_RE = re.compile(rf"\b{id_shapes.CANDIDATE}\b")
NEEDED_BY = ["提案", "要件定義", "設計"]
ANSWER_BY = ["内部", "顧客"]
INTERNAL = "内部"
# 案件の docs/lists.yaml に無いときの既定（render.py の問合せ一覧の Excel のプルダウン）
LISTS = {"inquiry_needed_by": {"label": "回答の要る時期", "values": NEEDED_BY},
         "inquiry_answer_by": {"label": "回答する側", "values": ANSWER_BY}}
INQ_META = """meta:
  title: 問合せ一覧
  renders_to:
    - {doc: DOC-P11, part: "1"}
  used_by: [PM, 発注元]
items:
"""


# ---------------------------------------------------------------- merge
def check_candidates(root: pathlib.Path) -> None:
    """候補のファイルに、前の版の道具で化けた見込みのキーが残っていれば ValueError（一覧へ写すと跡が消える）。
    merge の前にほかの原本を書く道具（tools/intake.py）は、何も書く前に呼ぶ。"""
    for p in sorted((root / CAND_DIR).glob("*.yaml")):
        text = p.read_text(encoding="utf-8")
        yaml.check_keys(text, yaml.safe_dump(yaml.safe_load(text), allow_unicode=True), p.relative_to(root).as_posix())


def merge(root: pathlib.Path, dry: bool) -> int:
    check_candidates(root)
    cands = sorted((root / CAND_DIR).glob("*.yaml"))
    new: list[dict] = []
    for p in cands:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        rows = spec_check.items_of(doc) if isinstance(doc, dict) else (doc or [])
        for it in rows:
            if isinstance(it, dict) and CAND_RE.fullmatch(str(it.get("id", ""))):
                new.append(it)
            else:
                print(f"飛ばした: {p.relative_to(root)} の {it.get('id') if isinstance(it, dict) else it}（id が C-XX-NN でない）")
    if not new:
        print("merge: 候補は 0 件")
        return 0
    inq = root / INQ_FILE
    text = inq.read_text(encoding="utf-8") if inq.exists() else INQ_META
    nxt = max((int(n) for n in re.findall(rf"\b{id_shapes.of('INQ', capture=True)}\b", text)), default=0) + 1
    mapping: dict[str, str] = {}
    lines = []
    for it in new:
        if it["id"] in mapping:
            print(f"重複: {it['id']}（2 つめ以降は飛ばす）")
            continue
        mapping[it["id"]] = f"INQ-{nxt:03d}"
        nxt += 1
        row = {"id": mapping[it["id"]]} | {k: v for k, v in it.items() if k != "id"}
        row.setdefault("status", "下書き")
        row["from_candidate"] = it["id"]
        dumped = yaml.safe_dump([row], allow_unicode=True, sort_keys=False, width=1000)
        lines.append(re.sub(r"^", "  ", dumped, flags=re.M).rstrip(" ").rstrip("\n") + "\n")
    out = text if text.endswith("\n") else text + "\n"
    out = re.sub(r"^items:[ \t]*\[\][ \t]*$", "items:", out, flags=re.M)   # 改行は残す（消すと次の行がつながる）
    if not re.search(r"^items:\s*$", out, re.M):
        out += "items:\n"
    out += "".join(lines)
    print("| 候補 | 振った番号 |\n|---|---|")
    for c, n in mapping.items():
        print(f"| {c} | {n} |")
    if dry:
        print(f"merge（dry-run）: {len(mapping)} 件。書いていない")
        return 0
    yaml.safe_load(out)  # 壊していないか
    yaml.check_keys(text, out, INQ_FILE)
    inq.parent.mkdir(parents=True, exist_ok=True)
    inq.write_text(out, encoding="utf-8")
    replaced = 0
    files = list((root / "docs").rglob("*.yaml")) + list((root / "specs").rglob("*.yaml")) + list((root / "specs").rglob("*.feature"))
    for p in files:
        if CAND_DIR in str(p.relative_to(root)) or p == inq:
            continue   # 問合せ一覧の from_candidate（元の候補の番号）は残す
        s = p.read_text(encoding="utf-8")
        t = CAND_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), s)
        if t != s:
            p.write_text(t, encoding="utf-8")
            replaced += 1
    for p in cands:
        p.unlink()
    left = sorted({m.group(0) for p in (root / "docs").rglob("*.yaml") if p != inq for m in CAND_RE.finditer(p.read_text(encoding="utf-8"))})
    print(f"merge: {len(mapping)} 件を足し、{replaced} ファイルの参照を置き換え、候補のファイル {len(cands)} 本を消した")
    if left:
        print(f"置き換えられなかった候補の参照: {', '.join(left)}（どの候補ファイルにも無い）")
        return 1
    return 0


# ---------------------------------------------------------------- link（行単位で足す）
def _flow_add(line: str, key: str, value: str) -> str:
    """1 行の {…} の項目に key: [value] を足す。"""
    m = re.search(rf"(\b{key}:\s*)(\[[^\]]*\]|[^,}}]+)", line)
    if m:
        cur = m.group(2).strip()
        vals = [x.strip() for x in cur.strip("[]").split(",") if x.strip()] if cur.startswith("[") else ([cur] if cur else [])
        if value in vals:
            return line
        return line[: m.start(2)] + "[" + ", ".join(vals + [value]) + "]" + line[m.end(2):]
    i = line.rfind("}")
    return line[:i].rstrip() + f", {key}: [{value}]" + line[i:]


def add_ref(path: pathlib.Path, item_id: str, key: str, value: str) -> bool:
    """path の中の id が item_id の項目の key（リスト）に value を足す。足したら True。"""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    pat = re.compile(rf"^(\s*)-\s*(\{{)?\s*id:\s*[\"']?{re.escape(item_id)}[\"']?\s*(,|}}|$)")
    for i, ln in enumerate(lines):
        m = pat.match(ln)
        if not m:
            continue
        if m.group(2):   # 1 行の {…}
            if not ln.rstrip().endswith("}"):
                raise ValueError(f"{path.name}: {item_id} は複数行にまたがる {{…}} で、足せない")
            new_ln = _flow_add(ln.rstrip("\n"), key, value) + "\n"
            if new_ln == ln:
                return False
            lines[i] = new_ln
        else:            # 複数行
            ind = len(m.group(1)) + 2
            j, found = i + 1, None
            while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) >= ind):
                if re.match(rf"^\s{{{ind}}}{key}:", lines[j]):
                    found = j
                j += 1
            if found is None:
                lines.insert(i + 1, " " * ind + f"{key}: [{value}]\n")
            else:
                rest = lines[found].split(":", 1)[1].split(" #")[0].strip()
                if rest.startswith("["):
                    vals = [x.strip() for x in rest.strip("[]").split(",") if x.strip()]
                    if value in vals:
                        return False
                    lines[found] = " " * ind + f"{key}: [{', '.join(vals + [value])}]\n"
                elif rest:
                    if rest == value:
                        return False
                    lines[found] = " " * ind + f"{key}: [{rest}, {value}]\n"
                else:    # 次の行からのリスト
                    k, pad = found + 1, ind + 2
                    while k < len(lines) and re.match(rf"^\s{{{ind},}}-\s", lines[k]):
                        if lines[k].split("-", 1)[1].split(" #")[0].strip() == value:
                            return False
                        pad = len(lines[k]) - len(lines[k].lstrip())   # 今ある並びの字下げにそろえる（キーと同じ深さの書き方もある）
                        k += 1
                    lines.insert(k, " " * pad + f"- {value}\n")
        new = "".join(lines)
        yaml.safe_load(new)  # 壊していないか
        path.write_text(new, encoding="utf-8")
        return True
    raise ValueError(f"{path.name}: {item_id} の行が見つからない")


def link(root: pathlib.Path, dry: bool) -> int:
    rep = spec_check.Report()
    repo = spec_check.Repo(root, rep)
    rows, targets = spec_check.inquiry_links(repo)
    todo: list[tuple[str, str, str, str]] = []   # (ファイル, 項目, key, 値)
    for tid, (_where, blocks) in targets.items():
        for b in sorted(blocks):
            if b in rows and tid in rows[b][1]:
                continue
            w = rows[b][0] if b in rows else repo.ids.get(b)
            if w and w.startswith(("docs/01-requirements", "docs/02-design")):
                todo.append((w, b, "inquiry" if tid.startswith("INQ") else "question", tid))
    for rid, (_where, refs) in rows.items():
        for t in sorted(refs):
            if t in targets and rid not in targets[t][1]:
                todo.append((targets[t][0], t, "blocks", rid))
    print("| ファイル | 項目 | 足す | 値 |\n|---|---|---|---|")
    for w, i, k, v in todo:
        print(f"| {w} | {i} | {k} | {v} |")
    if dry:
        print(f"link（dry-run）: {len(todo)} 件。書いていない")
        return 0
    done, failed = 0, []
    for w, i, k, v in todo:
        try:
            done += add_ref(root / w, i, k, v)
        except ValueError as e:
            failed.append(str(e))
    for f in failed:
        print(f"足せなかった: {f}")
    print(f"link: {done} 件を足した（足せなかったもの {len(failed)} 件）")
    return 1 if failed else 0


# ---------------------------------------------------------------- triage（回答の要る時期・回答する側の初期値）
def is_internal(row) -> bool:
    """回答する側が内部の問合せか。内部の問合せは客先向けの成果物に出さない（社内用の別ファイルに出す）。"""
    return isinstance(row, dict) and row.get("answer_by") == INTERNAL


def client_view(doc):
    """客先向けの成果物に使う問合せ一覧（内部の問合せの行を除く）。"""
    if isinstance(doc, dict) and isinstance(doc.get("items"), list):
        return {**doc, "items": [r for r in doc["items"] if not is_internal(r)]}
    return doc


def without_summary(doc):
    """文書の問合せの表に使う中身（概要の欄を除く。概要は「どこで決まったか」の表にだけ出す。tools/origins.py）。"""
    if isinstance(doc, dict) and isinstance(doc.get("items"), list):
        return {**doc, "items": [{k: v for k, v in r.items() if k != "summary"} if isinstance(r, dict) else r for r in doc["items"]]}
    return doc


HIDDEN = "\ue000"   # 内部の問合せの ID を消した所の印（tidy が前後の語ごと落とす。文書には残さない）
HIDDEN_WORD = "開発側の確認事項"   # 文の中の名詞で、落とすと文が壊れる所に置く言い方
# 問合せの ID（「INQ-115〜119」の形の範囲も）
_MENTION = re.compile(rf"(?<![A-Za-z0-9-]){id_shapes.of('INQ', capture=True)}(?:[ \t]*[〜～~][ \t]*(?:INQ-)?(\d+))?(?![\d-])")


def numbers_of(rows) -> set[int]:
    """問合せの行の ID の番号。"""
    return {int(m.group(1)) for r in rows if (m := re.fullmatch(id_shapes.of("INQ", capture=True), str(r.get("id") or "")))}


def _span(m) -> range:
    a = int(m.group(1))
    return range(a, max(a, int(m.group(2) or a)) + 1)


def mentions(text: str, numbers: set[int]) -> list[str]:
    """文に出ている、numbers の番号の問合せの ID（範囲の中に入るものも）。"""
    found = {n for m in _MENTION.finditer(text) for n in _span(m) if n in numbers}
    return [f"INQ-{n:03d}" for n in sorted(found)]


def hide_ids(text: str, numbers: set[int]) -> str:
    """文の中の内部の問合せの ID を、前後の区切り・括弧ごと落とす（範囲は展開して、内部でない ID だけを並べる）。"""
    def one(m):
        span = _span(m)
        if not any(n in numbers for n in span):
            return m.group(0)
        width = len(m.group(1))
        return "・".join([f"INQ-{n:0{width}d}" for n in span if n not in numbers]) or HIDDEN
    # 文書の中の ID へのリンク（番号の形「No.115」のものも）は、リンクごと置き換える
    linked = re.sub(rf'<a class="ref" href="#id-{id_shapes.of("INQ", capture=True)}"[^>]*>[^<]*</a>',
                    lambda m: HIDDEN if int(m.group(1)) in numbers else m.group(0), text)
    out = _MENTION.sub(one, linked)
    return out if out == text else tidy(out)


def tidy(text: str) -> str:
    """HIDDEN の印を、前後の語ごと消す。並び・括弧の中なら区切りか括弧ごと落とし、升の全部なら「—」、文の中の名詞なら HIDDEN_WORD にする。"""
    sep = r"[ \t]*[・、,，][ \t]*"
    name = rf"(?:{id_shapes.BODY_RE.pattern}|{id_shapes.PREFIX_NUM}|No\.\d+|</a>)"   # 並びの隣の番号（「、」は文の区切りにも使うので、隣が番号のときだけ並びとみなす）
    s = re.sub(rf"{HIDDEN}(?:{sep}{HIDDEN})+", HIDDEN, text)
    s = re.sub(rf"{HIDDEN}{sep}(?=<a |{name})|(?<!は)(?<!は ){HIDDEN}[ \t]*・[ \t]*", "", s)
    s = re.sub(rf"({name}){sep}{HIDDEN}", r"\1", s)   # 前がただの数字や語なら、「、」「・」は文の区切りなので残す
    s = re.sub(rf"[ \t]*・[ \t]*{HIDDEN}(?=[ \t]*(?:[・、。，,）)<\"\n]|$))", "", s)
    s = re.sub(rf"[ \t]*[（(][ \t]*{HIDDEN}[ \t]*[）)]", "", s)
    s = re.sub(rf'(?<==")[ \t]*{HIDDEN}[ \t]*(?=")', "", s)
    s = re.sub(rf"\A[ \t]*{HIDDEN}[ \t]*\Z|(?<=>)[ \t]*{HIDDEN}[ \t]*(?=<)", "—", s)
    s = re.sub(rf"(?:問合せ(?:一覧)?[ \t]*)?{HIDDEN}[ \t]*(?=[ぁ-んァ-ヶ一-龠])", HIDDEN_WORD, s)
    s = re.sub(rf"(?:問合せ(?:一覧)?[ \t]*)?{HIDDEN}", HIDDEN_WORD, s)
    return re.sub(rf"(?<=[ぁ-んァ-ヶ一-龠])[ \t]+(?={HIDDEN_WORD})", "", s)


# openpyxl は日本語を「&#21839;」の形で書く。そのままでは前後の語と範囲の「〜」が読めない（「&#10;」などの制御の字は残す）
_CHAR_REF = re.compile(r"&#(\d+);")
_ENCODING = re.compile(r"""(<\?xml[^>]*encoding=)(["'])(?:us-ascii|ascii)\2""", re.I)


def _plain_xml(text: str) -> str:
    text = _CHAR_REF.sub(lambda m: chr(int(m.group(1))) if int(m.group(1)) >= 0xA0 else m.group(0), text)
    return _ENCODING.sub(r"\1\2UTF-8\2", text, count=1)


def hide_in_file(path: pathlib.Path, numbers: set[int]) -> None:
    """客先向けの生成物（HTML・Office のファイル）の内部の問合せの ID を書き換える。変わらなければ書かない。"""
    if path.suffix == ".html":
        text = path.read_text(encoding="utf-8")
        new = hide_ids(text, numbers)
        if new != text:
            path.write_text(new, encoding="utf-8")
    elif path.suffix in (".xlsx", ".pptx", ".docx"):
        with zipfile.ZipFile(path) as z:
            parts = [(i, z.read(i)) for i in z.infolist()]
        changed = False
        for n, (info, data) in enumerate(parts):
            if re.match(r"^(ppt|word|xl)/.*\.xml$", info.filename):
                text = data.decode("utf-8")
                if not mentions(plain := _plain_xml(text), numbers):
                    continue
                new = hide_ids(plain, numbers)
                if new != plain:
                    parts[n], changed = (info, new.encode("utf-8")), True
        if changed:
            with zipfile.ZipFile(path, "w") as z:
                for info, data in parts:
                    z.writestr(info, data)


def initial_triage(row: dict) -> tuple[dict, str]:
    """問合せ 1 件の初期値の案と、needed_by の理由。"""
    why = []
    if row.get("stage") in ("要件", "見積もり"):
        why.append(f"止める段が{row['stage']}")
    if row.get("kind") in ("矛盾", "抜け"):
        why.append(f"種類が{row['kind']}")
    need = "要件定義" if why else "設計"
    return {"needed_by": need, "answer_by": "顧客"}, "・".join(why) or "設計の中で決められる"


def set_missing(path: pathlib.Path, item_id: str, fields: dict) -> None:
    """id が item_id の項目に、まだ無い項目（値 1 つ）を足す。原本の書き方（1 行の {…} か複数行か）は崩さない。"""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    pat = re.compile(rf"^(\s*)-\s*(\{{)?\s*id:\s*[\"']?{re.escape(item_id)}[\"']?\s*(,|}}|$)")
    for i, ln in enumerate(lines):
        m = pat.match(ln)
        if not m:
            continue
        if m.group(2):
            if not ln.rstrip().endswith("}"):
                raise ValueError(f"{path.name}: {item_id} は複数行にまたがる {{…}} で、足せない")
            body = ln.rstrip("\n")
            j = body.rfind("}")
            lines[i] = body[:j].rstrip() + "".join(f", {k}: {v}" for k, v in fields.items()) + body[j:] + "\n"
        else:
            ind = len(m.group(1)) + 2
            lines[i + 1:i + 1] = [" " * ind + f"{k}: {v}\n" for k, v in fields.items()]
        new = "".join(lines)
        yaml.safe_load(new)  # 壊していないか
        path.write_text(new, encoding="utf-8")
        return
    raise ValueError(f"{path.name}: {item_id} の行が見つからない")


def triage(root: pathlib.Path, apply: bool) -> int:
    inq = root / INQ_FILE
    doc = yaml.safe_load(inq.read_text(encoding="utf-8")) if inq.exists() else None
    todo = []
    for row in spec_check.items_of(doc or {}):
        if not isinstance(row, dict) or not row.get("id") or naming.sumi(row.get("status")) in spec_check.DONE_INQ:
            continue
        first, why = initial_triage(row)
        add = {k: v for k, v in first.items() if k not in row}
        if add:
            todo.append((str(row["id"]), add, why))
    if not todo:
        print("triage: 答えがまだで、振り分けを書いていない問合せは 0 件")
        return 0
    print("| 問合せ | 回答の要る時期（needed_by） | 回答する側（answer_by） | 理由 |\n|---|---|---|---|")
    for i, add, why in todo:
        print(f"| {i} | {add.get('needed_by', '（書いてある）')} | {add.get('answer_by', '（書いてある）')} | {why} |")
    if not apply:
        print(f"triage: {len(todo)} 件の案。書いていない（--apply で書く。提案までに要るもの・内部で答えるものは人が直す）")
        return 0
    failed = []
    for i, add, _ in todo:
        try:
            set_missing(inq, i, add)
        except ValueError as e:
            failed.append(str(e))
    for f in failed:
        print(f"足せなかった: {f}")
    print(f"triage: {len(todo) - len(failed)} 件に書いた。提案までに要るもの・内部で答えるものは人が直す")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["merge", "link", "triage"])
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true", help="triage の案を、書いていない行にだけ書く")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    if a.cmd == "triage":
        return triage(root, a.apply and not a.dry_run)
    return merge(root, a.dry_run) if a.cmd == "merge" else link(root, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
