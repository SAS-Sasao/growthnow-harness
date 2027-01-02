"""切り直し（tools/wbs_phases.py）で、いつも成り立つ事（独立レビュー rev104 の 3 件。統括 2026-12-25 の決め）。

1 件ずつの見本でなく、どの行・どの番号・どの失敗の位置でも成り立つ事として確かめる。
- 人の書いた日付・名前・日数・担当は、切り直しの前後で 1 字も変わらない（仮の日付で人の日付を動かさない。仮の側をフェーズの期間に収める）
- 番号で指す所は全部、前と同じ名前のフェーズ（か、その分かれた先）を指す。番号を持つのに道具が知らないキーがあれば落ちる
- 書き込みのどこで失敗しても、全部のファイルが前と同じ。もう 1 回回すと正しく終わる
- 案内の手順（phases --write。中で前後関係の並べ直しまで回る）を最後まで回した後、W5・W12 が 0 件
フェーズの原本は目録（docs/documents.yaml の legend.phases）のものを使う。
"""
import copy
import datetime as dt
import os
import pathlib
import pytest
import re

import yaml

import wbs_deps
import wbs_phases as P
from test_render import make
from test_wbs_phases import PLAN as BASE_PLAN, TEST_PLAN

TOOL_FROM = ("設計", "要件の想定", "目録")
NUM = re.compile(r"^\d+(\.\d+)*$")
REF_KEYS = {"wbs", "phase", "phases", "after", "depends_on", "not_after"}
HUMAN_FIELDS = ("start", "end", "task", "days", "owner", "by")

# 人の書いた総合テストの行（4.2）の下に、道具が仮に置いた行の日付が広く入っている（rev104 指摘 1 の形）。
# 人の書いた日付どうしは前後関係が合う形にしてある（W5 の 0 件を確かめる前提）
PLAN = (BASE_PLAN
        .replace('{key: "st:BR-001", from: 設計, phase: "4",',
                 '{key: "st:BR-001", from: 設計, phase: "4", start: "2027-11-01", end: "2027-12-20",')
        .replace('task: 受入テストの支援, deliverable: 受入テストの記録,',
                 'task: 受入テストの支援, deliverable: 受入テストの記録, start: "2027-12-13", end: "2027-12-17", days: 3, owner: SH-01,')
        .replace('{wbs: "4.1.2", task: 外部 IF の接続のテスト, start: "2027-10-18"', '{wbs: "4.1.2", task: 外部 IF の接続のテスト, start: "2027-11-15"')
        .replace('{wbs: "5.1", task: 移行の予行, start: "2027-11-08"', '{wbs: "5.1", task: 移行の予行, start: "2027-12-01"')
        + """
deliverables:
  - {what: 要件定義書一式, wbs: "1", gate: req/v1}
  - {what: 基本設計書と詳細設計書, wbs: "2", gate: spec/v1}
  - {what: 受注の基本設計書, wbs: "2"}
  - {what: 結合テストの記録, wbs: "4.1"}
  - {what: 移行の結果, wbs: "5"}
meetings:
  - {name: 開発の定例, frequency: 週 1 回, phase: "4"}
""")

ESTIMATE = """
meta: {title: 見積}
items:
  - {id: E-1, wbs: "2.1", task: 受注の設計, days: 10}
  - {id: E-2, wbs: "4.2", task: 総合テスト, days: 8}
  - id: E-3
    wbs: "4.1.2"
    task: 外部 IF の接続のテスト
    days: 5
contracts:
  - {name: 準委任（要件定義）, phases: ["1"]}
  - {name: 請負（設計から受入まで）, phases: ["2", "3", "4"]}
work_days:
  types:
  - key: 総合テスト-業務
    name: 業務の通しのテスト
    phase: 総合テスト
    wbs:
    - '4.2'
"""

DECISIONS = """
meta: {title: 決定の記録}
items:
  - id: DC-001
    title: 日程の決め
    schedule:
      - {phase: 設計, wbs: '2', note: 設計の承認 2027-08-27}
      - {phase: 総合テスト, wbs: '4.2'}
      - {phase: 移行, wbs: '5'}
"""

LEDGER = """
meta: {title: フェーズ完了台帳}
phases:
  - id: PH-3
    name: 設計
    status: 実施中
    gate: spec/v1
conditions:
  - {id: PH-3-C1, phase: PH-3, check: ゲートの記録, text: フェーズゲートを通した記録がある, result: 未確認, evidence: ""}
"""

FILES = {P.PLAN: PLAN, P.TEST_PLAN: TEST_PLAN, P.ESTIMATE: ESTIMATE,
         "docs/00-project/decisions.yaml": DECISIONS, "docs/00-project/phases.yaml": LEDGER}


def _root(tmp_path: pathlib.Path) -> pathlib.Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    return make(tmp_path, FILES)


def _snap(root: pathlib.Path) -> dict[str, bytes]:
    """ファイルの中身の一覧。切り直しの記録（runs/ の *-phase-cutover.yaml）は名前と中身に回した時刻が入るので、時刻を除いて比べる。"""
    out = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel, data = str(p.relative_to(root)), p.read_bytes()
        if re.search(r"runs/\d{8}-\d{6}-phase-cutover\.yaml$", rel):
            rel = re.sub(r"\d{8}-\d{6}-", "", rel)
            data = re.sub(rb"(?m)^(run_id|started): .*$", b"", data)
        out[rel] = data
    return out


def _y(root, rel):
    return yaml.safe_load((root / rel).read_text(encoding="utf-8"))


def _human(plan: dict, gone: set[str]) -> dict:
    """人の書いた行（分けて消える束ねの行 gone と、道具の作った行を除く）→ 日付・名前・日数・担当。"""
    out = {}
    for r in plan.get("schedule") or []:
        if isinstance(r, dict) and str(r.get("task")) not in gone:
            out[("schedule", str(r.get("task")))] = {k: r.get(k) for k in HUMAN_FIELDS if k in r}
    for x in (plan.get("wbs") or {}).get("items") or []:
        if isinstance(x, dict) and str(x.get("from") or "") not in TOOL_FROM:
            out[("item", str(x.get("task")), str(x.get("deliverable")))] = {k: x.get(k) for k in HUMAN_FIELDS if k in x}
    return out


def _gone(plan: dict, res) -> set[str]:
    """切り直しで消える束ねの行の名前（第 1 階層の束ねと、その下の束ね）。"""
    return set(res.split_of) | {str(r.get("task")) for r in plan.get("schedule") or [] if str(r.get("wbs")) in res.expand}


def _d(v):
    return dt.date.fromisoformat(str(v)[:10]) if v else None


def _walk(x, path=()):
    """(キーの道, 値) を、番号を持ちうるキー（REF_KEYS）の文字の値ごとに返す。"""
    if isinstance(x, dict):
        for k, v in x.items():
            if str(k) in REF_KEYS:
                for y in (v if isinstance(v, list) else [v]):
                    if isinstance(y, (str, int, float)) and NUM.match(str(y)):
                        yield "/".join(path + (str(k),)), str(y)
            yield from _walk(v, path + (str(k),))
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v, path)


# ---------------------------------------------------------------- 1 人の日付を動かさない
def test_人の書いた日付_名前_日数_担当は_切り直しの前後で_1_字も変わらない(tmp_path):
    root = _root(tmp_path)
    before = _y(root, P.PLAN)
    res = P.split(before, P.load_phases(root))
    assert P.run(root, True) == 0
    after = _y(root, P.PLAN)
    gone = _gone(before, res)
    old, new = _human(before, gone), _human(after, gone)
    assert set(old) <= set(new), f"人の行が消えた: {sorted(set(old) - set(new))}"
    changed = {k: (old[k], new[k]) for k in old if old[k] != new[k]}
    assert not changed, f"人の行が変わった: {changed}"


def test_道具が仮に置いた行の日付は_入ったフェーズの期間に収める(tmp_path):
    root = _root(tmp_path)
    assert P.run(root, True) == 0
    plan = _y(root, P.PLAN)
    tops = {str(r["wbs"]): r for r in plan["schedule"] if "." not in str(r["wbs"])}
    out = []
    for x in plan["wbs"]["items"]:
        top = tops.get(str(x.get("phase")))
        if str(x.get("from") or "") in TOOL_FROM and top and x.get("start") and x.get("end"):
            if _d(x["start"]) < _d(top["start"]) or _d(x["end"]) > _d(top["end"]):
                out.append((x.get("key"), x["start"], x["end"], top["task"], top["start"], top["end"]))
    assert not out, f"フェーズの期間からはみ出す仮の行: {out}"


def test_人の書いた日付どうしが合わないときは_直さずに知らせる(tmp_path):
    plan = yaml.safe_load(PLAN)
    for x in plan["wbs"]["items"]:
        if x.get("task") == "受入テストの支援":   # 人の行が、人の書いた受入テスト（4.3 12-01〜12-17）の期間を越える
            x["end"] = "2027-12-24"
    res = P.split(plan, P.load_phases(make(tmp_path, {})))
    by = {r["task"]: r for r in res.schedule}
    assert (by["受入テスト（発注元が行う）"]["start"], by["受入テスト（発注元が行う）"]["end"]) == ("2027-12-01", "2027-12-17")
    assert any("受入テストの支援" in n and "人" in n for n in res.notes), res.notes


# ---------------------------------------------------------------- 2 番号で指す所
@pytest.mark.listing
def test_番号を持つキーは全部_道具の台帳にある():
    """番号を持ちうるキーの所（見本・雛形・この試験の原本）が、道具の台帳（P.REFS）に全部ある。知らないキーがあれば落ちる。"""
    known = {path for _, path, _ in P.REFS}
    root = pathlib.Path(P.ROOT)
    srcs = {f"fixture:{rel}": yaml.safe_load(body) for rel, body in FILES.items()}
    fast = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # push の前に回すので速い読み手で読む（キーの名前を見るだけ）
    for p in sorted((root / "templates").rglob("*.yaml")):
        try:
            srcs[str(p.relative_to(root))] = yaml.load(p.read_text(encoding="utf-8"), Loader=fast)
        except yaml.YAMLError:
            continue
    unknown = sorted({(src, path) for src, d in srcs.items() for path, _ in _walk(d) if path not in known})
    assert not unknown, f"番号を持つのに道具が知らないキー: {unknown}"


def _name_of(plan: dict) -> dict[str, str]:
    return {str(r["wbs"]): str(r.get("task")) for r in plan.get("schedule") or [] if isinstance(r, dict)}


# 並びの行を前後で突き合わせる鍵（行の並びの道 → 鍵の項目）
IDENT = {"schedule": ("task",), "wbs/items": ("task", "deliverable"), "master_schedule/phases": ("name",), "levels": ("name",),
         "items": ("id",), "contracts": ("name",), "deliverables": ("what",), "work_days/types": ("key",)}
SELF = {"levels/wbs", "master_schedule/phases/wbs"}   # 行が自分のフェーズを指す所（分けてできた行は、分けた先の自分を指す）


def _rows(doc, path: str) -> dict[tuple, list[str]]:
    """path（例 wbs/items/phase）の所の値を、並びの行の鍵ごとに（番号の並び）。"""
    keys = path.split("/")
    base, field = "/".join(keys[:-1]), keys[-1]
    rows = [doc]
    for k in keys[:-1]:
        nxt = []
        for r in rows:
            v = r.get(k) if isinstance(r, dict) else None
            nxt += v if isinstance(v, list) else ([v] if v is not None else [])
        rows = nxt
    out = {}
    for r in rows:
        if isinstance(r, dict) and field in r:
            v = r[field]
            out[tuple(str(r.get(k)) for k in IDENT[base])] = [str(y) for y in (v if isinstance(v, list) else [v]) if NUM.match(str(y))]
    return out


def test_番号で指す所は全部_前と同じ名前のフェーズか_その分かれた先を指す(tmp_path):
    root = _root(tmp_path)
    phases = P.load_phases(root)
    before = {rel: _y(root, rel) for rel in FILES}
    assert P.run(root, True) == 0
    after = {rel: _y(root, rel) for rel in FILES}
    old_names, new_names = _name_of(before[P.PLAN]), _name_of(after[P.PLAN])

    def canon(name):   # 名前 → 原本のフェーズの名前（人の書いた「受入テスト（発注元が行う）」も受入テスト）。下の行は名前のまま
        m = P.match(name, phases)
        return m[0] if len(m) == 1 else name

    def to(name):   # 前の名前の行が、切り直しの後に指してよい名前（同じ名前か、分かれた先）
        return {canon(name)} | set(P.match(name, phases))
    bad, seen = [], 0
    for rel, path, how in P.REFS:
        if rel not in before or path == "schedule/wbs":
            continue
        if how == "知らせる":       # 記録・文の番号は書き換えない（知らせる）
            if list(_walk(before[rel])) != list(_walk(after[rel])) and rel != P.PLAN:
                bad.append((rel, path, "書き換えた"))
            continue
        olds, news = _rows(before[rel], path), _rows(after[rel], path)
        for ident, nv in news.items():
            ov = olds.get(ident)
            if ov is None:      # 分けてできた行（全体テスト計画の段・大日程のフェーズ）は、自分の名前の行を指す
                src = next((o for o in olds if ident[0] in to(o[0]) - {o[0]}), None)
                if src is None:
                    continue
                ov = olds[src]
                allowed = {canon(ident[0])} if path in SELF else set().union(*(to(old_names.get(o, "?")) for o in ov))
            else:
                allowed = set().union(*(to(old_names.get(o, "?")) for o in ov)) if ov else set()
            seen += len(nv)
            for n in nv:
                if canon(new_names.get(n, "?")) not in allowed:
                    bad.append((rel, path, ident, ov, nv, n, new_names.get(n), sorted(allowed)))
            for o in ov:            # 前に指していた名前は、後でも（分かれた先のどれかで）指している
                if not {canon(new_names.get(n, "?")) for n in nv} & to(old_names.get(o, "?")) and ident in olds:
                    bad.append((rel, path, ident, "指さなくなった", o, old_names.get(o)))
    assert seen > 20, seen
    assert not bad, f"番号の付け替えが名前と合わない: {bad}"


def test_分けた行の成果物は_名前か目録かゲートで行き先を決め_決まらなければ知らせる(tmp_path):
    root = _root(tmp_path)
    res = P.split(_y(root, P.PLAN), P.load_phases(root))
    assert P.run(root, True) == 0
    plan = _y(root, P.PLAN)
    names = _name_of(plan)
    by = {d["what"]: names.get(str(d["wbs"])) for d in plan["deliverables"]}
    assert by["要件定義書一式"] == "要件定義"
    assert by["受注の基本設計書"] == "基本設計"                 # 名前で 1 つに決まる
    assert by["基本設計書と詳細設計書"] == "詳細設計"           # 名前で決まらず、ゲート spec/v1 のフェーズ
    assert by["結合テストの記録"] in ("内部結合テスト", "外部結合テスト")
    assert by["移行の結果"] == "移行"
    assert any("結合テストの記録" in n for n in res.notes), res.notes          # 決まらなかったので知らせる


def test_決定の記録と会議の番号は書き換えず_読み替えを知らせる(tmp_path):
    root = _root(tmp_path)
    before = (root / "docs/00-project/decisions.yaml").read_bytes()
    res = P.split(_y(root, P.PLAN), P.load_phases(root), decisions=_y(root, "docs/00-project/decisions.yaml"))
    assert any("DC-001" in n and "読み替え" in n for n in res.notes), res.notes
    assert any("開発の定例" in n for n in res.notes), res.notes
    assert P.run(root, True) == 0
    assert (root / "docs/00-project/decisions.yaml").read_bytes() == before


# ---------------------------------------------------------------- 3 書き込みの一括と巻き戻し
def _count_calls(root, monkeypatch, name, obj):
    calls = []
    orig = getattr(obj, name)

    def spy(*a, **k):
        calls.append(a[0] if a else None)
        return orig(*a, **k)
    monkeypatch.setattr(obj, name, spy)
    assert P.run(root, True) == 0
    monkeypatch.setattr(obj, name, orig)
    return len(calls)


def test_書き込みのどこで失敗しても_全部のファイルが前と同じで_もう_1_回回すと正しく終わる(tmp_path, monkeypatch):
    good = _root(tmp_path / "good")
    n_text = _count_calls(good, monkeypatch, "write_text", pathlib.Path)
    want = _snap(good)
    n_rep = _count_calls(_root(tmp_path / "count"), monkeypatch, "replace", os)
    n_bytes = _count_calls(_root(tmp_path / "count-b"), monkeypatch, "write_bytes", pathlib.Path)
    assert n_text >= 4 and n_rep >= 1 and n_bytes >= 1, (n_text, n_rep, n_bytes)
    cases = ([("write_text", pathlib.Path, i) for i in range(1, n_text + 1)] + [("replace", os, i) for i in range(1, n_rep + 1)]
             + [("write_bytes", pathlib.Path, i) for i in range(1, n_bytes + 1)])
    for name, obj, at in cases:
        root = _root(tmp_path / f"{name}-{at}")
        before = _snap(root)
        orig, n = getattr(obj, name), [0]

        def boom(*a, _orig=orig, _at=at, _n=n, **k):
            _n[0] += 1
            if _n[0] == _at:
                raise OSError(f"試しの失敗（{_at} 回目）")
            return _orig(*a, **k)
        monkeypatch.setattr(obj, name, boom)
        try:
            rc = P.run(root, True)
        finally:
            monkeypatch.setattr(obj, name, orig)
        assert rc == 1, (name, at)
        assert _snap(root) == before, f"{name} の {at} 回目で失敗した後、ファイルが前と違う"
        assert P.run(root, True) == 0, (name, at)
        assert _snap(root) == {k.replace(str(good), str(root)): v for k, v in want.items()}, f"{name} の {at} 回目の後の回し直しが、失敗の無い回と違う"


# ---------------------------------------------------------------- 書き込みの途中の中断（rev104 #117 指摘 3）
def test_置き換えの途中で中断されても_全部を前の中身に戻してから投げ直す(tmp_path, monkeypatch):
    import pytest
    n_rep = _count_calls(_root(tmp_path / "count"), monkeypatch, "replace", os)
    for at in range(1, n_rep + 1):
        root = _root(tmp_path / f"int-{at}")
        before = _snap(root)
        orig, n = os.replace, [0]

        def stop(*a, _at=at, _n=n, _orig=orig, **k):
            _n[0] += 1
            if _n[0] == _at:
                raise KeyboardInterrupt
            return _orig(*a, **k)
        monkeypatch.setattr(os, "replace", stop)
        try:
            with pytest.raises(KeyboardInterrupt):
                P.run(root, True)
        finally:
            monkeypatch.setattr(os, "replace", orig)
        assert _snap(root) == before, f"置き換えの {at} 回目で中断した後、ファイルが前と違う"


# ---------------------------------------------------------------- 4 案内の手順の後
def test_案内の手順を最後まで回した後_W5_と_W12_が_0_件(tmp_path):
    import wbs_plan
    root = _root(tmp_path)
    plan0 = _y(root, P.PLAN)
    w5_before = [m for lv, c, m in wbs_deps.check(plan0, root) if lv == "error" and c == "W5"]
    assert not w5_before, f"前提: 切り直しの前に人の日付どうしの破れが無い {w5_before[:3]}"
    assert wbs_plan.main(["phases", "--write", "--root", str(root)]) == 0
    plan = _y(root, P.PLAN)
    w5 = [m for lv, c, m in wbs_deps.check(plan, root) if lv == "error" and c == "W5"]
    w12 = P.check(plan, P.load_phases(root)) + P.check_kinds(root, plan)
    assert not w5, w5[:5]
    assert not w12, w12


# ---------------------------------------------------------------- 束ねた行に人が書いた項目（rev104 2 回目 K5。統括の決め 2026-12-25）
# 担当は、行き先が 1 つに決まるときだけ移す。決まらないときは写さず、注記に「前の束ねた行の担当: ○○」と残し、「確かめる」に出す。
# 注記は分けた行の全部に写す。状態と実績は写さずに知らせる
def test_束ねた行の注記は分けた行に写し_担当は決まらなければ注記に残し_状態と実績は写さずに知らせる(tmp_path):
    plan = yaml.safe_load(PLAN)
    for r in plan["schedule"]:
        if r["task"] == "設計":
            r["by"], r["note"] = ["SH-18"], "業務のまとまりごとに進める"
        if r["task"] == "結合テスト":
            r["note"] = "実装の済んだまとまりから始める"
        if r["task"] == "テスト":
            r["status"], r["actual_start"] = "実施中", "2027-10-01"
    res = P.split(plan, P.load_phases(make(tmp_path, {})))
    by = {r["task"]: r for r in res.schedule}
    for t in ("基本設計", "詳細設計"):
        note = str(by[t].get("note"))
        assert "by" not in by[t] and "前の束ねた行の担当: SH-18" in note and "業務のまとまりごとに進める" in note, by[t]
    for t in ("内部結合テスト", "外部結合テスト"):
        assert "実装の済んだまとまりから始める" in str(by[t].get("note")), by[t]
    assert not [t for t, r in by.items() if r.get("status") == "実施中" or r.get("actual_start")], "状態と実績を分けた行に写した"
    assert any("テスト" in n and "実施中" in n and "決め直す" in n for n in res.notes), res.notes
    assert any("設計" in n and "SH-18" in n and "担当" in n for n in res.notes), res.notes   # 「確かめる」に出す


def test_束ねた行の担当は_行き先が_1_つに決まるならその行へ移す(tmp_path):
    plan = {"schedule": [
        {"wbs": "1", "task": "基本設計", "start": "2027-06-01", "end": "2027-07-30"},
        {"wbs": "2", "task": "設計", "start": "2027-06-01", "end": "2027-08-27", "by": ["SH-18"], "note": "設計の取りまとめ"},
        {"wbs": "2.1", "task": "受注の詳細設計", "start": "2027-07-01", "end": "2027-08-27"},
    ]}
    res = P.split(plan, P.load_phases(make(tmp_path, {})))
    row = next(r for r in res.schedule if r["wbs"] == "2")   # 詳細設計の第 1 階層（人の書いた「受注の詳細設計」が上がる）
    assert row.get("by") == ["SH-18"] and "設計の取りまとめ" in str(row.get("note")), row


def _values_of(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _values_of(v)
    elif isinstance(x, list):
        for v in x:
            yield from _values_of(v)
    elif x is not None:
        yield str(x)


def _split_rows(res, t, phases):
    """切り直しの後の第 1 階層の行のうち、フェーズ t の行（人の名前の行は原本の名前に当てて引く）。"""
    return [r for r in res.schedule if "." not in str(r["wbs"]) and (r["task"] == t or P.match(r["task"], phases) == [t])]


def test_人が書いた値は_切り直しの前後で全部どこかに残る_乱数で作った行(tmp_path):
    """人の値（担当・注記・状態・実績・決定・出典・任意の項目）を乱数で選んだ行に入れ、切り直しの後に残る所を分けて見る。
    - 束ねでない行の値: 切り直しの後の計画に残る
    - 束ねた行の値: 全部が「確かめる」（res.notes）に出る。そのうえで移せる物は結果にある（決定・出典は分けた行の全部に項目のまま。
      担当とほかの項目は行き先が 1 つのときその行に）
    計画の形は 3 つ: 原本（分けた先に新しい行がある）・分けた先が全部人の行・最初の分けた先だけが人の行（rev104 #117 の指摘）。"""
    import random
    phases = P.load_phases(make(tmp_path, {}))
    fields = ["by", "note", "status", "actual_start", "decision", "source", "memo", "label"]
    forms = [PLAN, ALL_HUMAN, FIRST_HUMAN]
    made = [0, 0, 0]
    linked = 0
    for seed in range(60):
        rnd = random.Random(seed)
        form = seed % 3
        plan = yaml.safe_load(forms[form])
        put = []
        rows = [r for r in plan["schedule"]] + [x for x in (plan.get("wbs") or {}).get("items") or [] if not x.get("from")]
        for i, r in enumerate(rnd.sample(rows, rnd.randint(1, len(rows)))):
            k = rnd.choice(fields)
            if k in r:
                continue
            v = f"人の値-{seed}-{i}"
            r[k] = [v] if k in ("by", "decision", "source") else v
            put.append((r.get("task"), k, v))
        before_plan = copy.deepcopy(plan)
        res = P.split(plan, phases)
        after = res.as_plan(plan)
        if res.split_of:
            made[form] += 1
        added = {(x["row"], x["field"]) for x in _link_records(res) if x["result"] == "足した"}
        assert _link_changes(before_plan, res) == added, f"seed {seed}: 決定・出典が変わった行と「足した」と出た行が違う"
        linked += bool(added)
        gone = {r["task"] for r in plan["schedule"]} - {r["task"] for r in res.schedule}   # 消えた大日程の行（束ねの行）
        notes = " ".join(res.notes)
        kept = " ".join(_values_of({k: v for k, v in after.items()}))
        for task, k, v in put:
            ts = res.split_of.get(task)
            if ts is None and task in gone and len(P.match(task, phases)) > 1:
                ts = P.match(task, phases)   # 束ねの下の束ね（「テスト」の下の「結合テスト」）は split_of に出ない
            if ts is None:
                assert v in kept, f"seed {seed}: 束ねでない行「{task}」の {k} が計画から消えた"
                continue
            assert v in notes, f"seed {seed}: 束ねた行「{task}」の {k}「{v}」が確かめるに無い"
            if k in ("decision", "source"):
                for t in ts:
                    got = [x for r in _split_rows(res, t, phases) for x in r.get(k) or []]
                    assert v in got, f"seed {seed}: 束ねた行「{task}」の {k} が分けた行「{t}」に項目として無い"
            elif len(ts) == 1 and k not in P.KEEP_OUT and k != "label":
                assert any(v in str(r.get(k)) for r in _split_rows(res, ts[0], phases)), f"seed {seed}: 行き先 1 つの {k} が移っていない"
    assert min(made) >= 10, f"前提: 束ねを作れた回が少ない {made}"
    assert linked >= 10, f"前提: 決定・出典を写した回が少ない {linked}"


# ---------------------------------------------------------------- 書き換えない文の中の名前と番号（rev104 2 回目 K4・K6）
def test_文の中の古い番号と_分けた段の古い名前は_書き換えずに場所を知らせる(tmp_path, capsys):
    files = dict(FILES)
    files[P.ESTIMATE] = ESTIMATE.replace("meta: {title: 見積}", "meta: {title: 見積}\nscope_note: 開発（WBS 2〜4）の合計。引き継ぎは WBS 5.1")
    files[P.TEST_PLAN] = TEST_PLAN + """
environments:
  - {id: ENV-1, name: 結合の環境, used_by: [結合テスト, 総合テスト]}
quality:
  defect_rate:
    - {level: 結合テスト, target: 0.5}
"""
    root = make(tmp_path, files)
    assert P.run(root, True) == 0
    out = capsys.readouterr().out
    assert "WBS 2〜4" in out and "WBS 5.1" in out, out[-2000:]
    assert "environments" in out and "defect_rate" in out and "結合テスト" in out, out[-2000:]
    est = (root / P.ESTIMATE).read_text(encoding="utf-8")
    assert "開発（WBS 2〜4）の合計" in est   # 文は書き換えない


# ---------------------------------------------------------------- 分けた先が全部人の行の束ね（rev104 #117 の止める指摘）
ALL_HUMAN = """
schedule:
  - {wbs: "1", task: 要件定義, start: "2027-03-01", end: "2027-05-31"}
  - {wbs: "2", task: 設計, start: "2027-06-01", end: "2027-08-27", by: [SH-18], note: 設計の取りまとめ, decision: [DC-9]}
  - {wbs: "2.1", task: 基本設計, start: "2027-06-01", end: "2027-07-30"}
  - {wbs: "2.2", task: 詳細設計, start: "2027-07-15", end: "2027-08-27"}
  - {wbs: "3", task: 実装, start: "2027-08-28", end: "2027-09-30"}
  - {wbs: "4", task: テスト, start: "2027-10-01", end: "2027-12-20", by: [SH-20], note: テストの取りまとめ, status: 実施中, source: [RFP-3]}
  - {wbs: "4.1", task: 内部結合テスト, start: "2027-10-01", end: "2027-10-30"}
  - {wbs: "4.2", task: 外部結合テスト, start: "2027-11-01", end: "2027-11-15"}
  - {wbs: "4.3", task: 総合テスト, start: "2027-11-16", end: "2027-12-05", source: MTG-2}
  - {wbs: "4.4", task: 受入テスト, start: "2027-12-06", end: "2027-12-20", by: [SH-99], source: [MTG-1]}
wbs:
  items:
    - {phase: "2", area: 共通, scope: 共通, task: 設計の取りまとめ, deliverable: 設計の進め方}
"""


def test_分けた先が全部人の行の束ねの値は_人の行を書き換えず_全部を確かめるに出し_記録に残す(tmp_path, capsys):
    root = make(tmp_path, {P.PLAN: ALL_HUMAN})
    plan = _y(root, P.PLAN)
    res = P.split(plan, P.load_phases(root))
    by = {r["task"]: r for r in res.schedule}
    # 人の行の名前・日付・担当は書き換えない。決定と出典は分けた行の全部に項目のまま写す（足すだけ。統括の決め 2026-12-25）
    assert by["基本設計"] == {"wbs": "2", "task": "基本設計", "start": "2027-06-01", "end": "2027-07-30", "decision": ["DC-9"]}
    assert by["詳細設計"].get("decision") == ["DC-9"] and "by" not in by["詳細設計"]
    assert by["受入テスト"].get("by") == ["SH-99"]
    assert by["受入テスト"]["source"] == ["MTG-1", "RFP-3"]                  # 別の値があれば消さずに足す
    assert by["内部結合テスト"]["source"] == ["RFP-3"]
    assert by["総合テスト"]["source"] == "MTG-2"                              # 1 つしか持てない形の値は変えずに知らせる
    assert any("総合テスト" in n and "RFP-3" in n and "MTG-2" in n for n in res.notes), res.notes
    text = " ".join(res.notes)
    for name, field, value in (("設計", "担当", "SH-18"), ("設計", "注記", "設計の取りまとめ"), ("設計", "decision", "DC-9"),
                               ("テスト", "担当", "SH-20"), ("テスト", "注記", "テストの取りまとめ"), ("テスト", "status", "実施中")):
        hit = [n for n in res.notes if f"「{name}」" in n and field in n and value in n]
        assert hit, (name, field, value, text[:1500])
    assert any("基本設計" in n and "詳細設計" in n and "SH-18" in n for n in res.notes)       # 移す先の候補
    assert P.run(root, True) == 0
    recs = sorted((root / "docs/00-project/runs").glob("*-phase-cutover.yaml"))
    assert recs, "切り直しの記録が無い"
    rec = recs[-1].read_text(encoding="utf-8")
    for v in ("SH-18", "設計の取りまとめ", "DC-9", "SH-20", "テストの取りまとめ", "実施中", "RFP-3"):
        assert v in rec, v


FIRST_HUMAN = """
schedule:
  - {wbs: "1", task: 要件定義, start: "2027-03-01", end: "2027-05-31"}
  - {wbs: "2", task: 設計, start: "2027-06-01", end: "2027-08-27", by: [SH-18], note: 設計の取りまとめ, decision: [DC-9], source: [RFP-2]}
  - {wbs: "2.1", task: 基本設計, start: "2027-06-01", end: "2027-07-30"}
  - {wbs: "2.2", task: 受注の詳細の設計書, start: "2027-07-15", end: "2027-08-27"}
  - {wbs: "3", task: 実装, start: "2027-08-28", end: "2027-09-30"}
wbs:
  items:
    - {phase: "2", area: 共通, scope: 共通, task: 設計の取りまとめ, deliverable: 設計の進め方}
"""


def test_最初の分けた先だけが人の行でも_束ねの値を確かめるに出す(tmp_path):
    plan = {"schedule": [
        {"wbs": "1", "task": "設計", "start": "2027-06-01", "end": "2027-08-27", "by": ["SH-18"], "note": "人の注記"},
        {"wbs": "1.1", "task": "基本設計", "start": "2027-06-01", "end": "2027-07-30"},
        {"wbs": "1.2", "task": "受注の詳細の設計書", "start": "2027-07-15", "end": "2027-08-27"},
    ]}
    phases = P.load_phases(make(tmp_path, {}))
    res = P.split(plan, phases)
    assert any("「設計」" in n and "SH-18" in n for n in res.notes), res.notes
    res = P.split(yaml.safe_load(FIRST_HUMAN), phases)
    top = {r["task"]: r for r in res.schedule if "." not in str(r["wbs"])}
    for t in ("基本設計", "詳細設計"):
        assert top[t].get("decision") == ["DC-9"] and top[t].get("source") == ["RFP-2"], top[t]
    for v in ("SH-18", "設計の取りまとめ", "DC-9", "RFP-2"):
        assert any("「設計」" in n and v in n for n in res.notes), (v, res.notes)


# ---------------------------------------------------------------- 実績のある道具の行（rev104 #117 指摘 1）
def test_実績か工程の日付のある道具の行は_予定を動かさず_外れを知らせる(tmp_path):
    plan = yaml.safe_load(PLAN)
    for x in plan["wbs"]["items"]:
        if x.get("key") == "st:BR-001":
            x["actual_start"] = "2027-11-10"
        if x.get("key") == "it:IT-01:P1":
            x["start"], x["end"] = "2027-09-20", "2027-10-20"
            x["steps"] = [{"name": "仕様", "start": "2027-09-20", "end": "2027-09-30"}]
    res = P.split(plan, P.load_phases(make(tmp_path, {})))
    got = {x.get("key"): x for x in res.items}
    assert (got["st:BR-001"]["start"], got["st:BR-001"]["end"]) == ("2027-11-01", "2027-12-20")
    assert (got["it:IT-01:P1"]["start"], got["it:IT-01:P1"]["end"]) == ("2027-09-20", "2027-10-20")
    assert any("st:BR-001" in n or "注文を登録できるか" in n for n in res.notes), res.notes


# ---------------------------------------------------------------- 「WBS」の語の無い文の番号（rev104 #117 指摘 2）
def test_WBS_の語の無い文の古い番号も候補として知らせ_書き換えない(tmp_path, capsys):
    files = dict(FILES)
    files[P.PLAN] = PLAN.replace("  - {name: 開発の定例, frequency: 週 1 回, phase: \"4\"}",
                                 "  - {name: 開発の定例, frequency: 週 1 回, phase: \"4\", decides_here: \"設計の承認（2.2）・受入（4.4）\"}")
    files[P.ESTIMATE] = ESTIMATE.replace("meta: {title: 見積}", "meta: {title: 見積}\nmethod: {note: \"要件定義書 §2.2 と RFP 4.1 による。1.5 倍で見る\"}")
    root = make(tmp_path, files)
    assert P.run(root, True) == 0
    out = capsys.readouterr().out
    assert "2.2" in out and "4.4" in out and "decides_here" in out, out[-3000:]
    assert "§2.2" not in out and "RFP 4.1" not in out and "1.5 倍" not in out, out[-3000:]   # 番号でない物は拾わない
    assert "設計の承認（2.2）・受入（4.4）" in (root / P.PLAN).read_text(encoding="utf-8")   # 書き換えない


# ---------------------------------------------------------------- 決定・出典を足した行ごとの知らせと記録（rev104 #117 指摘 9。統括の決め 2026-12-25）
def _link_changes(before_plan: dict, res) -> set:
    """切り直しの前後で決定・出典の値が変わった第 1 階層の行（行の名前, 項目）。新しく作った行は前の値を無しとして比べる。"""
    old = {r["task"]: r for r in before_plan["schedule"]}
    out = set()
    for r in res.schedule:
        if "." in str(r["wbs"]):
            continue
        for k in P.LINKS:
            if r.get(k) not in (None, "", []) and r.get(k) != (old.get(r["task"]) or {}).get(k):
                out.add((r["task"], k))
    return out


def _link_records(res) -> list[dict]:
    return [x for x in res.record if x.get("field") in P.LINKS and "result" in x]


def test_決定と出典の結果は_分けた行ごとに_足した_同じ_変えないの_3_つで出て_実際の行と合う(tmp_path):
    """rev104 の 4 つの形: 値なし・同じ値・1 つしか書けない別の値・一覧の別の値。実際に変えた行だけが「足した」になる。"""
    plan_text = ALL_HUMAN.replace("task: 受入テスト,", "task: 受入テスト（発注元が行う）,").replace(
        'task: 外部結合テスト, start: "2027-11-01", end: "2027-11-15"}', 'task: 外部結合テスト, start: "2027-11-01", end: "2027-11-15", source: [RFP-3]}')
    root = make(tmp_path, {P.PLAN: plan_text})
    before = _y(root, P.PLAN)
    res = P.split(_y(root, P.PLAN), P.load_phases(root))
    recs = {x["row"]: x for x in _link_records(res) if x["from"] == "テスト" and x["field"] == "source"}
    want = {
        "内部結合テスト": (None, ["RFP-3"], "足した"),
        "外部結合テスト": (["RFP-3"], ["RFP-3"], "同じ"),
        "総合テスト": ("MTG-2", "MTG-2", "変えない"),
        "受入テスト（発注元が行う）": (["MTG-1"], ["MTG-1", "RFP-3"], "足した"),
    }
    assert set(recs) == set(want), recs
    rows = {r["task"]: r for r in res.schedule}
    for name, (b, a, how) in want.items():
        x = recs[name]
        assert (x["before"], x["after"], x["result"], x["human"]) == (b, a, how, True), (name, x)
        assert rows[name].get("source") == a, (name, rows[name])
    # 実際に変えた行 = 「足した」と出た行
    assert _link_changes(before, res) == {(x["row"], x["field"]) for x in _link_records(res) if x["result"] == "足した"}
    # 知らせは分けた行ごとに 1 件。まとめの文は出さない
    say = [n for n in res.notes if "「テスト」" in n and "RFP-3" in n]
    assert len(say) == 4, say
    assert not [n for n in res.notes if "全部に写した" in n or "全部（" in n], res.notes
    one = lambda row: [n for n in say if f"「{row}」" in n]
    assert all(len(one(r)) == 1 for r in want), say
    assert "人の行" in one("内部結合テスト")[0] and "足した" in one("内部結合テスト")[0] and "なし" in one("内部結合テスト")[0]
    assert "もともと同じ" in one("外部結合テスト")[0] and "変えていない" in one("外部結合テスト")[0]
    assert "1 つしか書けない" in one("総合テスト")[0] and "MTG-2" in one("総合テスト")[0] and "変えていない" in one("総合テスト")[0]
    n = one("受入テスト（発注元が行う）")[0]
    assert "人の行" in n and "足した" in n and "MTG-1" in n and n.index("MTG-1") < n.rindex("RFP-3"), n
    # 記録（runs/）にも行ごとに同じ中身
    assert P.run(root, True) == 0
    rec = yaml.safe_load(sorted((root / "docs/00-project/runs").glob("*-phase-cutover.yaml"))[-1].read_text(encoding="utf-8"))
    got = {x["row"]: x for x in rec["bundle_values"] if x.get("from") == "テスト" and x.get("field") == "source"}
    for name, (b, a, how) in want.items():
        assert {k: got[name][k] for k in ("row", "field", "before", "after", "human", "result")} == {
            "row": name, "field": "source", "before": b, "after": a, "human": True, "result": how}, got[name]
