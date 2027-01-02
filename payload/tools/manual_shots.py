"""manual_shots — 操作マニュアル（DOC-O03）の手順と、テストで撮った画面の写しをつなぐ（後でやること 399）。

手順の shot に写しの番号（IT-01_P01_S02。エビデンスの画像の名前の頭と同じ）を書いた所だけに載せる。画面の番号だけから写しを選ばない。
番号は撮った時の番号で、手順の番号ではない（手順を足しても消しても、shot を振り直さない）。
写しの番号は 2 種類。どちらも、撮るのは tools/evidence_capture.py の Recorder（screen・mark の約束は .claude/skills/build-loop/references/evidence.md）。
  IT-…  結合テストのエビデンス（out/evidence）の写し。判定が OK の回の物だけを使う（判定は tools/evidence_book.py。仕様を直した後の記録・差し替えた画像は OK にならない）
  UM-…  説明書向けのデータで撮る回（out/manual-shots）の写し。説明書の手順をなぞる試験で撮り、説明書の番号で記録する（テストの成績には数えない）。
        そのシナリオの直近の回が失敗していないこと・撮った後に画像が変わっていないことを見る

out/ は Git に入らないので、文書はそこから作らない。文書に使う写しと印の控えを原本の置き場（docs/03-operations/manual-shots/。Git に入る）へ写し、
そこから作る。撮った後に 1 回打つ:  uv run python tools/manual_shots.py keep

印は、撮った時に控えた部品の名前と種類が、手順の最初の文の「」の名前と操作に合う時だけ付ける。撮る前に原本が写しを指していれば、撮った後に手順の文が変われば付けない。
どれか見分けられない部品（名前が無い・同じ名前が画面に 2 つ以上ある）は、呼び名が文にあり、撮影の中で 1 つだけで、撮った時の文のままの時だけ付ける。
合わない時は印の無い写しにして知らせる（誤った印より、印の無い方がよい）。

検査（tools/ops_docs.py の check から回る。shot を 1 つも書いていない案件には何も言わない。どれも知らせるだけで、凍結と CI を止めない）:
  OM9  画面の番号（screen）があるのに、画面の写しを指していない手順がある
  OM10 指した写しを載せられない: 置き場に写しが無い・写した後に変わった・撮った後に画面の定義か仕様が変わった・画面の番号や印を照らせない
  OM11 手順と写しが食い違う: 番号の形・原本に無い番号・画面の番号の違い・写しに無い印の名前（撮った記録が無い場所でも出す）
  OM12 載せる写しに試験用の字（e2e・架空など）が写っている。説明書向けのデータで撮り直す
  OM14 手順の文と印が合わないので、印を付けていない
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import io
import json
import pathlib
import re
import sys
import unicodedata

import evidence_book as EB
import evidence_capture as EC
import id_shapes
import level_cover as LC
import source_yaml as yaml

MANUAL = EC.MANUAL
SHOTS = "out/manual-shots"
STORE = "docs/03-operations/manual-shots"   # 文書に使う写しと印の控え（Git に入る）
INDEX = f"{STORE}/index.json"
KEEP = "uv run python tools/manual_shots.py keep"
SIZE_AIM = 150_000                          # 置き場の写し 1 枚の目安。超えれば色の数を減らす（画素の大きさは変えない）
REF = re.compile(rf"^({id_shapes.of(*(LC.PREFIX[lv] for lv in EB.IT_LEVELS), 'UM')})_P(\d+)_([SE])(\d+)$")
NO_MARK = "なし"


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _steps(items: list) -> list[tuple[str, int, dict]]:
    """(項目の ID, 手順の番号, 手順)。番号は表の番号と同じで、項目の中の並び。"""
    return [(_s(i.get("id")), n, s if isinstance(s, dict) else {}) for i in items if isinstance(i, dict)
            for n, s in enumerate(i.get("steps") or [], 1)]


def _items(root: pathlib.Path) -> list:
    p = root / MANUAL
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
    return [i for i in (d.get("items") if isinstance(d, dict) else None) or [] if isinstance(i, dict)]


def _parse(ref: str) -> tuple[str, int, str, int] | None:
    m = REF.match(ref)
    return (m.group(1), int(m.group(2)), m.group(3), int(m.group(4))) if m else None


def _label(item: str, n: int) -> str:
    return f"{item} 手順 {n}"


def _own(runs: list[dict], item: str, pat: int, kind: str, no: int) -> tuple[dict | None, pathlib.Path | None, str]:
    """説明書向けに撮った回の (記録の行, 回のフォルダ, 使えない理由)。そのシナリオを撮った直近の回だけを見る。"""
    for run in reversed(runs):
        mine = [r for r in run["records"] if r.get("it") == item and str(r.get("pattern"))[1:].isdigit() and int(str(r.get("pattern"))[1:]) == pat]
        if not mine:
            continue
        if run["clouded"] or any(r.get("error") or r.get("capture_error") or r.get("aborted") or r.get("skipped") or r.get("result") == "NG" for r in mine):
            return None, None, "直近の撮影が失敗しているので使わない（撮り直す）"
        got = [r for r in mine if r.get("kind") == ("step" if kind == "S" else "expect") and r.get("no") == no]
        return (got[-1], run["dir"], "") if got else (None, None, "直近の撮影にこの手順の記録が無い")
    return None, None, "撮った記録が無い"


class _Records:
    """撮った記録（out/）。指された番号の写しのうち、使ってよい物を返す。"""

    def __init__(self, root: pathlib.Path, keys: list[tuple]):
        self.root = root
        self.tests, self.own = EB.load_runs(root / EB.EVIDENCE), EB.load_runs(root / SHOTS)
        spec = EB.load_spec(root) if any(not k[0].startswith("UM-") for k in keys) else []
        self.patterns = {(it, int(p[1:])): p for it, p in EB._pat_index(spec) if p[1:].isdigit()}
        self.judged = EB.results(root, spec, self.tests) if spec else {}

    def take(self, key: tuple) -> tuple[dict | None, pathlib.Path | None, str]:
        """(控え, 画像, 使えない理由)。"""
        it, pat, kind, no = key
        if it.startswith("UM-"):
            where = SHOTS
            rec, folder, why = _own(self.own, it, pat, kind, no)
            if rec is None:
                return None, None, why
        else:
            where = EB.EVIDENCE
            if (it, pat) not in self.patterns:
                return None, None, "結合テストの原本に無い番号"
            got = self.judged[(it, self.patterns[(it, pat)])]
            rec, folder = got["steps" if kind == "S" else "expects"].get(no), got["dir"]
            if folder is None or (rec is None and got["verdict"] == "OK"):
                return None, None, "撮った記録が無い"
            if got["verdict"] != "OK":
                return None, None, f"直近の回の判定が {got['verdict']} なので使わない（{got['note']}）"
        screen = _s(rec.get("screen"))
        if screen and _s(rec.get("screen_sha")) != EC.screen_sha(self.root, screen):
            return None, None, f"撮った後に画面の定義が変わった（{screen}）。画面の試験を回して撮り直す"
        guide = rec.get("guide") if isinstance(rec.get("guide"), dict) else {}
        image = EB.evidence_file(folder, {"image": guide.get("image") if guide else rec.get("image")}, "image")
        if image is None:
            return None, None, "撮った画像が無いか開けない"
        if it.startswith("UM-") and (rec.get("sha256") or {}).get(image.name) != EC.sha256(image):   # テストの写しの差し替えは、判定が見る
            return None, None, "画像が撮った後に変わっている（撮り直す）"
        runs = self.own if it.startswith("UM-") else self.tests
        head = next((r.get("meta") or {} for r in runs if r["dir"] == folder), {})
        seen = guide if guide else rec   # 載せる写しを撮った時の、試験用の字の控え
        mine = {(r.get("pattern"), r.get("no")): r["guide"] for run in (self.own if it.startswith("UM-") else self.tests) if run["dir"] == folder
                for r in run["records"] if r.get("it") == it and isinstance(r.get("guide"), dict)}
        labels = collections.Counter(_s(m.get("mark")) for g in mine.values() for m in g.get("marks") or [] if isinstance(m, dict))
        entry = {"screen": screen, "screen_sha": _s(rec.get("screen_sha")), "from": where,
                 "marks": [{**m, **({"dup": True} if labels[_s(m.get("mark"))] > 1 else {})} for m in guide.get("marks") or [] if isinstance(m, dict)],
                 **{k: _s(head.get(k)) for k in ("spec_tag", "commit", "started")},
                 **({"test_words": seen["test_words"]} if "test_words" in seen else {}),
                 **({"spec_sha": rec["spec_sha"]} if not it.startswith("UM-") and rec.get("spec_sha") else {})}
        return entry, image, ""


def _index(root: pathlib.Path) -> dict:
    p = pathlib.Path(root) / INDEX
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except ValueError:
        return {}
    got = d.get("shots") if isinstance(d, dict) else None
    return {k: v for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}


def _stored(root: pathlib.Path, entry: dict | None) -> tuple[pathlib.Path | None, str]:
    """置き場の画像と、使えない理由。"""
    image = EB.evidence_file(pathlib.Path(root) / STORE, {"image": (entry or {}).get("image")}, "image")
    if image is None:
        return None, "置き場の画像が無いか開けない"
    if EC.sha256(image) != entry.get("sha256"):
        return None, "置き場の画像が、写した後に変わっている"
    return image, ""


def _refs(items: list) -> list[str]:
    return list(dict.fromkeys(ref for _, _, s in _steps(items) if (ref := _s(s.get("shot"))) and _parse(ref)))


def _shrink(path: pathlib.Path) -> bytes:
    """置き場に置く中身。目安を超える写しは色の数を減らす。印の場所は画素で控えるので、大きさは変えない。"""
    data = path.read_bytes()
    if len(data) <= SIZE_AIM:
        return data
    from PIL import Image
    with Image.open(path) as im:
        rgb = im.convert("RGB")
    for colors in (256, 128, 64, 32, 16):
        buf = io.BytesIO()
        rgb.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(buf, "PNG", optimize=True)
        if buf.tell() < len(data):
            data = buf.getvalue()
        if len(data) <= SIZE_AIM:
            break
    return data


def total(paths) -> str:
    files = sorted(set(paths))
    return f"画面の写し {len(files)} 枚・合計 {round(sum(f.stat().st_size for f in files) / 1024)} KB"


def keep(root: pathlib.Path) -> list[str]:
    """原本が指す写しを、撮った記録から置き場へ写す。返すのは知らせの行（最後は枚数と大きさの合計）。
    元の写しが無い・使えない時は、前に写した控えを消さずに残して知らせる。指さなくなった写しは外す。"""
    root = pathlib.Path(root)
    refs, old = _refs(_items(root)), _index(root)
    if not refs and not old:
        return ["原本の手順がどの写しも指していない（shot）"]
    records = _Records(root, [_parse(r) for r in refs])
    new: dict = {}
    lines: list[str] = []
    for ref in refs:
        entry, image, why = records.take(_parse(ref))
        if entry is not None:
            data, dest = _shrink(image), root / STORE / f"{ref}.png"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.is_file() or dest.read_bytes() != data:
                dest.write_bytes(data)
            new[ref] = {**entry, "image": dest.name, "sha256": EC.sha256(dest)}
            if len(data) > SIZE_AIM:
                lines.append(f"{ref}: 色を減らしても 150KB を超える（{round(len(data) / 1024)} KB）。撮る画面の大きさを見直す")
            if words := entry.get("test_words"):
                lines.append(f"{ref}: 試験用の字（{'・'.join(map(str, words))}）が写っている。Git に入れる前に、説明書向けのデータで撮り直す")
        elif ref in old and _stored(root, old[ref])[0]:
            new[ref] = old[ref]
            lines.append(f"{ref}: 前に写した控えを残した（{why}）")
        else:
            lines.append(f"{ref}: 写せない（{why}）")
    for ref, entry in old.items():   # この命令が前に写した画像のうち、使わなくなった物だけを外す
        name = _s(entry.get("image"))
        if name and name not in {e["image"] for e in new.values()} and pathlib.PurePath(name).name == name:
            (root / STORE / name).unlink(missing_ok=True)
            lines.append(f"{ref}: 原本が指さなくなった（か写せない）ので、置き場の画像を外した。打ち間違いなら Git から戻す")
    (root / STORE).mkdir(parents=True, exist_ok=True)
    (root / INDEX).write_text(json.dumps({"shots": new}, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return lines + [f"{total(root / STORE / e['image'] for e in new.values())}（{STORE}/ に写した。Git に入れる）"]


def behind(root: pathlib.Path, items: list) -> list[str]:
    """撮り直したのに、置き場へ写していない写しの番号（この場所に撮った記録がある時だけ分かる）。"""
    root = pathlib.Path(root)
    index, refs = _index(root), _refs(items)
    if not refs or not any((root / d).is_dir() for d in (EB.EVIDENCE, SHOTS)):
        return []
    records = _Records(root, [_parse(r) for r in refs])
    out = []
    for ref in refs:
        entry, image, _ = records.take(_parse(ref))
        if entry is not None and ref in index and EC._digest([hashlib.sha256(_shrink(image)).hexdigest(), entry["marks"]]) != \
                EC._digest([index[ref].get("sha256"), index[ref].get("marks")]):
            out.append(ref)
    return out


def placed(items: list, pictures: dict) -> list[str]:
    """文書に載る写しの番号の指紋（作った文書の属性に残すので、番号そのものは書かない）。"""
    return sorted({EC._digest(_s(s.get("shot"))) for i, n, s in _steps(items) if (i, n) in pictures})


def lost(root: pathlib.Path, marked: list[str]) -> list[str]:
    """前に作った文書が載せた写し（番号の指紋 marked）のうち、原本がまだ指しているのに、置き場に無くなった物の番号。"""
    root = pathlib.Path(root)
    index = _index(root)
    return [r for r in _refs(_items(root)) if EC._digest(r) in marked and _stored(root, index.get(r))[0] is None]


# ---------------------------------------------------------------- 印と手順の文を照らす
VERBS = (("press", r"押|クリック|タップ"), ("choose", r"選"), ("type", r"入れ|入力|直し|直す|書き|書く|記入"))
FITS = {"press": {"press", "check", "row", "group", "other"}, "type": {"type", "choose", "other"},
        "choose": {"choose", "check", "group", "press", "row", "other"}, "check": {"check", "group", "other"}}


def _norm(name: str) -> str:
    """部品の名前と「」の中の字を比べる形。空き・全角半角・必須の印・キーの案内は見ない。"""
    t = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))
    core = re.sub(r"\((?:F\d{1,2}(?:キー)?|必須|任意)\)|(?:F\d{1,2}|必須|任意|\*)+$", "", t)
    return core or t


def _verb(text: str) -> str:
    """手順の文の操作。最初の「」の後で、初めに出る動詞（「」が無ければ文の初めから）。取れなければ見ない。"""
    t = re.sub(r"「[^「」]*」", "", text[text.find("「"):] if "「" in text else text)
    if re.search(r"チェックを(?:入れ|付け|つけ|外)", t):
        return "check"
    got = [(m.start(), verb) for verb, shape in VERBS for m in re.finditer(shape, t)]
    return min(got)[1] if got else ""


def _box_ok(box, size: tuple[int, int]) -> bool:
    if not (isinstance(box, list) and len(box) == 4 and all(type(v) in (int, float) for v in box)):
        return False
    x, y, w, h = box
    return x >= -1 and y >= -1 and w > 0 and h > 0 and x + w <= size[0] + 1 and y + h <= size[1] + 1


def _first(do) -> str:
    """手順の最初の文（すること）。結果や注意の文の名前・操作は照らさない。"""
    text = str((do[0] if do else "") if isinstance(do, list) else do or "")
    return text.split("\n")[0].split("。")[0]


def _unsure(mark: dict) -> bool:
    """名前だけではどれか分からない部品（名前が無い・同じ名前が画面に 2 つ以上ある）。"""
    return not _norm(str(mark.get("part") or "")) or int(mark.get("same") or 1) > 1


def _mismatch(do, picked: list[dict], size: tuple[int, int]) -> str:
    """この手順に印を付けてはいけない理由。付けてよければ空。"""
    if any(m.get("hidden") for m in picked):
        return "部品が画面で隠れていた（見える所を指して撮り直す）"
    if not all(_box_ok(m.get("box"), size) for m in picked):
        return "印の場所の記録が壊れている（撮り直す）"
    sha = EC.step_sha(do)
    if any(m.get("texts") and sha not in m["texts"] for m in picked):
        return "撮った後に手順の文が変わった（撮り直して写す）"
    if not all(isinstance(m.get("part"), str) for m in picked):
        return "撮った記録に部品の名前が無い（撮り直す）"
    text = _first(do)
    names = {_norm(x): x for x in re.findall(r"「([^「」]*)」", text) if x.strip()}
    for m in picked:   # どれか分からない部品は、呼び名が文にあり、撮影の中で 1 つだけで、撮った時の文のままの時だけ付ける
        if not _unsure(m):
            continue
        label, what = _s(m.get("mark")), f"「{m['part']}」" if m.get("part") else "名前の無い部品"
        if label.isdigit() or not label:
            return f"{what}はどれか見分けられないのに、印の呼び名が番号だけ（撮る時と手順の mark に呼び名を付ける）"
        if m.get("dup"):
            return f"{what}はどれか見分けられないのに、撮影の中に呼び名「{label}」が 2 つ以上ある（呼び名を分けて撮る）"
        if _norm(label) not in _norm(re.sub(r"[「」]", "", text)):
            return f"{what}はどれか見分けられないので、呼び名「{label}」が手順の文に要る（例: 担当営業所の「追加」）"
        if sha not in (m.get("texts") or []):
            return f"{what}はどれか見分けられず、撮った時の手順の文の控えが合わない（原本に手順と mark を書いてから撮る）"
    parts = [_norm(m["part"]) for m in picked]
    named = [x for x in parts if x]
    if len(named) != len(parts):
        if names:
            return "名前の無い部品なのに、文に「」の名前がある"
    elif len(names) != len(parts) or set(names) != set(named):
        have = "・".join(f"「{m['part']}」" for m in picked)
        return f"文の「」の名前（{'・'.join(f'「{x}」' for x in names.values()) or '無し'}）と、印の部品の名前（{have}）が合わない。「」には押す・入れる部品の名前だけを書く"
    verb = _verb(text)
    if verb and any(m.get("kind") and m["kind"] not in FITS[verb] for m in picked):
        return "文の操作（押す・入れる・選ぶ）と部品の種類が合わない"
    return ""


def resolve(root: pathlib.Path, items: list) -> tuple[dict, list[tuple[str, str, str, str]]]:
    """手順ごとの載せる写し {(項目の ID, 手順の番号): {image, marks}} と、指摘。image は置き場のファイル、marks は印を付ける所 [x, y, 幅, 高さ]（写しの画素）。"""
    root = pathlib.Path(root)
    steps = _steps(items)
    refs = [(i, n, s, _s(s.get("shot"))) for i, n, s in steps if _s(s.get("shot"))]
    pictures: dict = {}
    found: list[tuple[str, str, str, str]] = []

    def say(code: str, item: str, msg: str) -> None:
        found.append(("warn", code, f"{MANUAL} {item}".rstrip(), msg))   # 絵のことで凍結と CI は止めない（名前つきで知らせる）

    if not refs:   # 写しを使い始めていない案件には何も言わない
        return pictures, found
    if bare := [_label(i, n) for i, n, s in steps if _s(s.get("screen")) and not _s(s.get("shot"))]:   # 画面の無い手順（システムの外の作業）は数えない
        say("OM9", "", f"画面の番号があるのに、画面の写しを指していない手順が {len(bare)} 件ある（{'・'.join(bare[:8])}{' ほか' if len(bare) > 8 else ''}）。"
                       "載せるなら、手順の shot に写しの番号（IT-01_P01_S02 か UM-01_P01_S02 の形）を書く")
    index = _index(root)
    keys = [_parse(ref) for _, _, _, ref in refs if _parse(ref)]
    records = _Records(root, keys)
    known = {_s(i.get("id")) for i in items if isinstance(i, dict)}
    used = collections.Counter(_parse(ref) for _, _, _, ref in refs)
    absent: dict[str, list[str]] = {}
    for item, n, step, ref in refs:
        who, key = _label(item, n), _parse(ref)
        if key is None:
            say("OM11", item, f"{who} の shot「{ref}」が写しの番号の形でない（IT-01_P01_S02。期待値を確かめた写しは IT-01_P01_E1。説明書向けに撮った写しは UM-01_P01_S02）")
            continue
        it, pat = key[0], key[1]
        if it.startswith("UM-"):
            if it not in known:
                say("OM11", item, f"{who} が指す写し {ref} の項目 {it} が、操作マニュアルの原本に無い")
                continue
        elif (it, pat) not in records.patterns:
            say("OM11", item, f"{who} が指す写し {ref} のシナリオとパターンが、結合テストの原本に無い")
            continue
        entry = index.get(ref)
        if entry is None:
            at, have = (SHOTS, records.own) if it.startswith("UM-") else (EB.EVIDENCE, records.tests)
            if not have:
                absent.setdefault(at, []).append(ref)
                continue
            why = records.take(key)[2]
            say("OM10", item, f"{who} が指す写し {ref} が原本の置き場（{STORE}）に無い: {why or f'撮った物はある。{KEEP} で写す'}")
            continue
        image, why = _stored(root, entry)
        if image is None:
            say("OM10", item, f"{who} が指す写し {ref} の{why}（撮り直して {KEEP}）")
            continue
        screen, want = _s(entry.get("screen")), _s(step.get("screen"))
        if not screen:
            say("OM10", item, f"{who} が指す写し {ref} に画面の番号が無い（撮る手順に screen を渡して撮り直す）")
            continue
        if not want:
            say("OM10", item, f"{who} に画面の番号（screen）が無いので、写し {ref}（{screen}）を照らせない")
            continue
        if want != screen:
            say("OM11", item, f"{who} の画面は {want} だが、指した写し {ref} は {screen} の写しである")
            continue
        if _s(entry.get("screen_sha")) != EC.screen_sha(root, screen):
            say("OM10", item, f"{who} が指す写し {ref} は古い: 撮った後に画面の定義が変わった（{screen}）。画面の試験を回して撮り直し、{KEEP}")
            continue
        if entry.get("spec_sha"):
            spec = EC.spec_pattern(root, it, records.patterns[(it, pat)])
            if not spec or EC.spec_sha(*spec) != entry["spec_sha"]:
                say("OM10", item, f"{who} が指す写し {ref} は古い: 撮った後に結合テストの仕様が変わった。テストを回して撮り直し、{KEEP}")
                continue
        marks = {_s(m.get("mark")): m for m in entry.get("marks") or [] if isinstance(m, dict)}
        sel = _s(step.get("mark"))
        if sel and sel != NO_MARK and sel not in marks:
            say("OM11", item, f"{who} の mark「{sel}」が写し {ref} に無い（ある印: {'・'.join(marks) or '無し'}）")
            continue
        if sel:
            picked = [] if sel == NO_MARK else [marks[sel]]
        elif marks and used[key] > 1:
            picked = []
            say("OM10", item, f"{who} と同じ写し {ref} を指す手順がほかにもあるので、印を付けない。手順の mark に印の名前を書く（ある印: {'・'.join(marks)}）")
        else:
            picked = list(marks.values())
        if picked and (why := _mismatch(step.get("do"), picked, EC._png_size(image))):
            say("OM14", item, f"{who} は手順の文と印が合わないので、印を付けていない（写し {ref}）: {why}")
            picked = []
        if "test_words" in entry:
            words = entry["test_words"]
            if words is None:
                say("OM12", item, f"{who} の写し {ref} は、撮った時に画面の字を読めず、試験用の字が写っていないかを確かめていない")
            elif words:
                say("OM12", item, f"{who} の写し {ref} に試験用の字（{'・'.join(map(str, words))}）が写っている。説明書向けのデータで撮り直す")
        pictures[(item, n)] = {"image": image, "marks": [m["box"] for m in picked]}
    for at, got in absent.items():
        how = "説明書向けの撮影" if at == SHOTS else "画面の試験"
        say("OM10", "", f"原本の置き場（{STORE}）に写しが無く、撮った記録（{at}）もこの場所に無い（{len(got)} 件: {'・'.join(got[:8])}{' ほか' if len(got) > 8 else ''}）。"
                        f"{how}を回してから {KEEP}")
    return pictures, found


def pictures(root: pathlib.Path, items: list) -> dict:
    return resolve(root, items)[0]


def check(root: pathlib.Path) -> list[tuple[str, str, str, str]]:
    items = _items(pathlib.Path(root))
    return resolve(root, items)[1] if items else []


def digest(root: pathlib.Path) -> str:
    """いま載る写しの控え（画像の中身と印）。置き場へ写し直したら、文書を作り直す（render_slides.stale_reasons）。載る写しが無ければ空。"""
    got = pictures(root, _items(pathlib.Path(root)))
    return EC._digest([[*k, EC.sha256(v["image"]), v["marks"]] for k, v in sorted(got.items())]) if got else ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="操作マニュアルの画面の写しを扱う")
    ap.add_argument("command", choices=["keep"], help="keep: 原本が指す写しと印の控えを、撮った記録から原本の置き場へ写す")
    ap.add_argument("--root", default=".", help="案件のフォルダ（既定はいまの場所）")
    a = ap.parse_args(argv)
    for line in keep(pathlib.Path(a.root)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
