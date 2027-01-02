"""manual_shots — 操作マニュアル（DOC-O03）の手順と、テストで撮った画面の写しをつなぐ（後でやること 399）。

手順の shot に写しの番号（IT-01_P01_S02。エビデンスの画像の名前の頭と同じ）を書いた所だけに載せる。画面の番号だけから写しを選ばない。
写しの番号は 2 種類。どちらも、撮るのは tools/evidence_capture.py の Recorder（screen・mark の約束は .claude/skills/build-loop/references/evidence.md）。
  IT-…  結合テストのエビデンス（out/evidence）の写し。判定が OK の回の物だけを使う（判定は tools/evidence_book.py。仕様を直した後の記録・差し替えた画像は OK にならない）
  UM-…  説明書向けのデータで撮る回（out/manual-shots）の写し。説明書の手順をなぞる試験で撮り、説明書の番号で記録する（テストの成績には数えない）。
        そのシナリオの直近の回が失敗していないこと・撮った後に画像が変わっていないことを見る

検査（tools/ops_docs.py の check から回る）:
  OM9  画面の番号（screen）があるのに、画面の写しを指していない手順がある（警告）
  OM10 指した写しを載せられない: 撮った記録が無い・合格していない・撮った後に画面の定義が変わった・画面の番号や印を照らせない（警告）
  OM11 手順と写しが食い違う: 番号の形・テストの原本に無い番号・画面の番号の違い・写しに無い印の名前（誤り）
  OM12 載せる写しに試験用の字（e2e・架空など）が写っている。説明書向けのデータで撮り直す（警告）
"""
from __future__ import annotations

import collections
import pathlib
import re

import evidence_book as EB
import evidence_capture as EC
import id_shapes
import level_cover as LC
import source_yaml as yaml

MANUAL = EC.MANUAL
SHOTS = "out/manual-shots"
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


def resolve(root: pathlib.Path, items: list) -> tuple[dict, list[tuple[str, str, str, str]]]:
    """手順ごとの載せる写し {(項目の ID, 手順の番号): {image, marks}} と、指摘。image はファイル、marks は印を付ける所 [x, y, 幅, 高さ]（写しの画素）。"""
    root = pathlib.Path(root)
    steps = _steps(items)
    refs = [(i, n, s, _s(s.get("shot"))) for i, n, s in steps if _s(s.get("shot"))]
    runs, shots = EB.load_runs(root / EB.EVIDENCE), EB.load_runs(root / SHOTS)
    pictures: dict = {}
    found: list[tuple[str, str, str, str]] = []

    def say(code: str, item: str, msg: str) -> None:
        found.append(("error" if code == "OM11" else "warn", code, f"{MANUAL} {item}", msg))

    if not refs and not runs and not shots:   # 写しも撮った記録も使わない案件には何も言わない
        return pictures, found
    if bare := [_label(i, n) for i, n, s in steps if _s(s.get("screen")) and not _s(s.get("shot"))]:   # 画面の無い手順（システムの外の作業）は数えない
        found.append(("warn", "OM9", MANUAL, f"画面の番号があるのに、画面の写しを指していない手順が {len(bare)} 件ある（{'・'.join(bare[:8])}{' ほか' if len(bare) > 8 else ''}）。"
                                             "載せるなら、手順の shot に写しの番号（IT-01_P01_S02 か UM-01_P01_S02 の形）を書く"))
    mine = [r for r in refs if r[3].startswith("UM-")]
    for at, have, group, how in ((EB.EVIDENCE, runs, [r for r in refs if r not in mine], "画面の試験"), (SHOTS, shots, mine, "説明書向けの撮影")):
        if group and not have:
            found.append(("warn", "OM10", MANUAL, f"撮った記録（{at}）がこの場所に無いので、画面の写しを載せられない（{len(group)} 件）。{how}を回してから作る"))
            refs = [r for r in refs if r not in group]
    spec = EB.load_spec(root) if any(not r[3].startswith("UM-") for r in refs) else []
    patterns = {(it, int(p[1:])): p for it, p in EB._pat_index(spec) if p[1:].isdigit()}
    judged = EB.results(root, spec, runs) if spec else {}
    known = {_s(i.get("id")) for i in items if isinstance(i, dict)}
    used = collections.Counter(_parse(ref) for _, _, _, ref in refs)
    for item, n, step, ref in refs:
        who, key = _label(item, n), _parse(ref)
        if key is None:
            say("OM11", item, f"{who} の shot「{ref}」が写しの番号の形でない（IT-01_P01_S02。期待値を確かめた写しは IT-01_P01_E1。説明書向けに撮った写しは UM-01_P01_S02）")
            continue
        it, pat, kind, no = key
        if it.startswith("UM-"):
            if it not in known:
                say("OM11", item, f"{who} が指す写し {ref} の項目 {it} が、操作マニュアルの原本に無い")
                continue
            rec, folder, why = _own(shots, it, pat, kind, no)
            if rec is None:
                say("OM10", item, f"{who} が指す写し {ref}: {why}")
                continue
        else:
            if (it, pat) not in patterns:
                say("OM11", item, f"{who} が指す写し {ref} のシナリオとパターンが、結合テストの原本に無い")
                continue
            got = judged[(it, patterns[(it, pat)])]
            rec, folder = got["steps" if kind == "S" else "expects"].get(no), got["dir"]
            if folder is None or (rec is None and got["verdict"] == "OK"):
                say("OM10", item, f"{who} が指す写し {ref} の撮った記録が無い")
                continue
            if got["verdict"] != "OK":
                say("OM10", item, f"{who} が指す写し {ref} は、直近の回の判定が {got['verdict']} なので使わない（{got['note']}）")
                continue
        screen, want = _s(rec.get("screen")), _s(step.get("screen"))
        if not screen:
            say("OM10", item, f"{who} が指す写し {ref} に画面の番号が無い（撮る手順に screen を渡して撮り直す）")
            continue
        if not want:
            say("OM10", item, f"{who} に画面の番号（screen）が無いので、写し {ref}（{screen}）を照らせない")
            continue
        if want != screen:
            say("OM11", item, f"{who} の画面は {want} だが、指した写し {ref} は {screen} の写しである")
            continue
        if _s(rec.get("screen_sha")) != EC.screen_sha(root, screen):
            say("OM10", item, f"{who} が指す写し {ref} は古い: 撮った後に画面の定義が変わった（{screen}）。画面の試験を回して撮り直す")
            continue
        guide = rec.get("guide") if isinstance(rec.get("guide"), dict) else {}
        image = EB.evidence_file(folder, {"image": guide.get("image") if guide else rec.get("image")}, "image")
        if image is None:
            say("OM10", item, f"{who} が指す写し {ref} の画像が無いか開けない")
            continue
        if it.startswith("UM-") and (rec.get("sha256") or {}).get(image.name) != EC.sha256(image):   # テストの写しの差し替えは、判定が見る
            say("OM10", item, f"{who} が指す写し {ref} の画像が、撮った後に変わっている（撮り直す）")
            continue
        marks = {_s(m.get("mark")): m.get("box") for m in guide.get("marks") or [] if isinstance(m, dict)}
        sel = _s(step.get("mark"))
        if sel and sel != NO_MARK and sel not in marks:
            say("OM11", item, f"{who} の mark「{sel}」が写し {ref} に無い（ある印: {'・'.join(marks) or '無し'}）")
            continue
        if sel:
            boxes = [] if sel == NO_MARK else [marks[sel]]
        elif marks and used[key] > 1:
            boxes = []
            say("OM10", item, f"{who} と同じ写し {ref} を指す手順がほかにもあるので、印を付けない。手順の mark に印の名前を書く（ある印: {'・'.join(marks)}）")
        else:
            boxes = list(marks.values())
        seen = guide if guide else rec   # 載せる写しを撮った時の、試験用の字の控え
        if "test_words" in seen:
            words = seen["test_words"]
            if words is None:
                say("OM12", item, f"{who} の写し {ref} は、撮った時に画面の字を読めず、試験用の字が写っていないかを確かめていない")
            elif words:
                say("OM12", item, f"{who} の写し {ref} に試験用の字（{'・'.join(map(str, words))}）が写っている。説明書向けのデータで撮り直す")
        pictures[(item, n)] = {"image": image, "marks": boxes}
    return pictures, found


def pictures(root: pathlib.Path, items: list) -> dict:
    return resolve(root, items)[0]


def check(root: pathlib.Path) -> list[tuple[str, str, str, str]]:
    items = _items(pathlib.Path(root))
    return resolve(root, items)[1] if items else []


def digest(root: pathlib.Path) -> str:
    """いま載る写しの控え（画像の中身と印）。作った後に撮り直したら、文書を作り直す（render_slides.stale_reasons）。載る写しが無ければ空。"""
    got = pictures(root, _items(pathlib.Path(root)))
    return EC._digest([[*k, EC.sha256(v["image"]), v["marks"]] for k, v in sorted(got.items())]) if got else ""
