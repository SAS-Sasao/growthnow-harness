"""伝票に残す時点の値と、今のマスタから引く値の決め（tools/master_values.py。spec_check の D33・D34）。

仕様は specs/master_values.yaml で、表の 1 行が試験 1 件になる。データと画面は、仕様の中の架空の販売管理の案件。
"""
import itertools
import pathlib
import subprocess
import sys

import check_levels as CHECK
import data_std as DS
import master_values as MV
import pytest
import spec_check
import yaml

HERE = pathlib.Path(__file__).resolve().parent
TOOL = HERE.parents[1] / "tools/master_values.py"
SPEC = yaml.safe_load((HERE / "specs/master_values.yaml").read_text(encoding="utf-8"))
KINDS = {"M": "マスタ", "C": "コード", "T": "トランザクション"}
NUMBER = {e["name"]: i for i, e in SPEC["entities"].items()}
ENTITIES = "specs/design/main/entities"


def cases(key):
    return [pytest.param(x, id=x["id"]) for x in SPEC[key]]


def dump(root, rel, data) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")


def attribute(text: str) -> dict:
    name, column, *rest = text.split(" ")
    return {"name": name, "column": column, "type": "string(20)", **({"pk": True} if "pk" in rest else {}),
            **{"fk": f"{x[1:]}.{column}" for x in rest if x.startswith(">")}}


def fields(rows, key, **more) -> list[dict]:
    """「名前 行き先 [入力]」の並びを、画面などの項目にする。more は、マスタを指す項目か、ただ 1 つの項目に足す欄。"""
    out = []
    for text in rows:
        name, to, *io = text.split(" ")
        out.append({"name": name, key: to} | ({"io": io[0] if io else "表示"} if key == "maps_to" else {}))
    return out


def project(root, case: dict):
    """仕様の 1 行から案件を作る。決めは、伝票の項目か、利用者などのデータそのものに書く。"""
    root.mkdir(exist_ok=True)
    (root / "project.yaml").write_text("project: {business: main}\n", encoding="utf-8")
    for eid, e in SPEC["entities"].items():
        doc = {"id": eid, "name": e["name"], "table": f"t{eid[3:]}", "kind": KINDS[e["kind"]], "attributes": [attribute(x) for x in e["items"]]}
        if e.get("period"):
            doc["history"] = {"way": "版の行", "columns": e["period"]}
        for at, decision in (case.get("set") or {}).items():
            name, _, item = at.partition(".")
            if name == e["name"]:
                row = next(a for a in doc["attributes"] if a["name"] == item) if item else doc
                row["master_values"] = decision
        dump(root, f"{ENTITIES}/{eid}.yaml", doc)
    more = {k: case[f] for k, f in (("format", "format"), ("master_live", "why")) if f in case}
    marked = lambda rows: [x | more if x.get("maps_to", x.get("to", "")).partition(".")[0] in ("医療機関", "商品", "納品先") or len(rows) == 1 else x for x in rows]   # noqa: E731
    if "screen" in case:
        dump(root, "docs/02-design/02-screens/screens.yaml", {"items": [{"id": "SC-01", "name": "受注一覧"}]})
        dump(root, "specs/design/main/screens/SC-01.yaml",
             {"id": "SC-01", "search": [{"name": "条件", "kind": "範囲", "maps_to": x} for x in case.get("search") or []], "fields": marked(fields(case["screen"], "maps_to"))})
    if "report" in case:
        dump(root, "docs/02-design/02-screens/reports.yaml", {"items": [{"id": "RP-01", "name": "受注の一覧表", "fields": marked(fields(case["report"], "maps_to"))}]})
    if "interface" in case:
        dump(root, "docs/02-design/03-interfaces/interfaces.yaml",
             {"items": [{"id": "IF-01", "name": "倉庫への出荷指示", "direction": case.get("direction", "送る"), "fields": marked(fields(case["interface"], "to"))}]})
    if "api" in case:
        props = lambda rows: {"type": "object", "properties": {f"p{k}": {"type": "string", "title": t.split(" ")[0], "x-maps-to": t.split(" ")[-1], **({"x-master-live": case["api_why"]} if "api_why" in case else {})} for k, t in enumerate(rows)}}   # noqa: E731
        op = {"x-id": "API-001", "summary": "受注照会", "responses": {
            "200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}}}, "400": {"description": "x"}}}
        if "request" in case:
            op["requestBody"] = {"content": {"application/json": {"schema": props(case["request"])}}}
        dump(root, "specs/design/main/openapi.yaml", {"openapi": "3.1.0", "paths": {case.get("path", "/orders"): {case.get("method", "get"): op}}, "components": {"schemas": {"Order": props(case["api"])}}})
    return root


def check(root) -> list[dict]:
    rep = spec_check.Report()
    MV.check(spec_check.Repo(root, rep), rep)
    return [i for i in rep.items if i["code"] in ("D33", "D34")]


def waiting(root) -> set[str]:
    """D33 が「決めが無い」と挙げる所。"""
    rep = spec_check.Report()
    return {f"{p.entity}.{p.item} → {p.master}" for p in MV.Book(spec_check.Repo(root, rep)).undecided()}


# ---------------------------------------------------------------- D33
def test_伝票がマスタを指す所を_外部キーの無い番号と操作した人も入れて全部挙げる(tmp_path):
    root = project(tmp_path, {})
    assert waiting(root) == set(SPEC["places"])
    got = check(root)
    assert {(i["rule"], i["level"]) for i in got} == {("D33", "warn")}
    assert len(got) == len({x.split(".")[0] for x in SPEC["places"]})      # 伝票 1 つに 1 行
    text = "\n".join(i["msg"] for i in got)
    assert all(x.split(".")[1].split(" →")[0] in text for x in SPEC["places"])


@pytest.mark.parametrize("case", cases("undecided"))
def test_決めを書いた所は挙げない(tmp_path, case):
    gone = {x for x in SPEC["places"] if x.split(" →")[0] in case["gone"]}
    assert len(gone) == len(case["gone"])
    assert waiting(project(tmp_path, case)) == set(SPEC["places"]) - gone


@pytest.mark.parametrize("case", cases("form"))
def test_決めの書き方の誤りは止める(tmp_path, case):
    got = [i["msg"] for i in check(project(tmp_path, case)) if i["level"] == "error"]
    if case["say"] is None:
        assert got == []
    else:
        assert len(got) == 1 and case["say"] in got[0], got


def test_2_つのマスタにある列の名前だけでは_そのマスタの値を持つとは言わない():
    a = lambda *cols: {"attributes": [{"name": c, "column": c} for c in cols]}   # noqa: E731
    ents = {"EN-1": {"kind": "マスタ", **a("code_a", "address", "clinic_name")}, "EN-2": {"kind": "マスタ", **a("code_b", "address")},
            "EN-3": {"kind": "トランザクション", **a("address")}, "EN-4": {"kind": "トランザクション", **a("clinic_name")}}
    assert not MV.reaches(ents, "EN-3", "EN-1") and not MV.reaches(ents, "EN-3", "EN-2")
    assert MV.reaches(ents, "EN-4", "EN-1") and not MV.reaches(ents, "EN-4", "EN-2")


# ---------------------------------------------------------------- D34
@pytest.mark.parametrize("case", cases("current"))
def test_残すと決めた値を今のマスタから出す所(tmp_path, case):
    got = [i for i in check(project(tmp_path, case)) if i["code"] == "D34"]
    assert [i["rule"] for i in got] == case["expect"], got
    assert case.get("say", "") in "".join(i["msg"] for i in got)


@pytest.mark.parametrize("why", ["", " ", ".", "—", "TODO", "todo: 後で書く", "TBD", "なし", "未定", "（未定）", "要確認", "理由", "未定です", "特になし", "不明"])
def test_中身の無い理由では外れない(tmp_path, why):
    got = check(project(tmp_path, {"set": {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"]}, "why": why,
                                   "screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"]}))
    assert [i["rule"] for i in got if i["code"] == "D34"] == ["D34"]


def shown(root, *args) -> str:
    return subprocess.run([sys.executable, str(HERE.parents[1] / "tools/spec_check.py"), "--root", str(root), *args], capture_output=True, text=True).stdout


@pytest.mark.parametrize("args", [(), ("--release", "spec")])
@pytest.mark.parametrize("more, want", [
    ({"why": "承認の前の受注だけを出すため", "screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"]}, ["理由を書いて外した項目: 1", "「医療機関名」", "承認の前の受注だけ"]),
    ({"format": "コードと医療機関名を並べて出す", "screen": ["医療機関 受注ヘッダ.医療機関"]}, ["書式の文にだけ名前がある項目: 1", "「医療機関」"]),
    ({"screen": ["医療機関 受注ヘッダ.医療機関 入力", "受注日 受注ヘッダ.受注日", "医療機関名 医療機関.医療機関名"]}, ["登録する所の項目: 1", "「医療機関名」"])])
def test_止めていない項目は_結果の一番上に_数と名前で出す(tmp_path, args, more, want):
    """凍結を承認する人が、何百行の表の前に見る。"""
    text = shown(project(tmp_path, {"set": {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"]}, **more}), *args)
    head = text[:text.index("| 重さ |")]
    assert text.startswith("### 人が見る") and all(x in head for x in [*want, "受注一覧"]), head


def test_止めていない項目が多ければ_数と先頭の_20_件と_全部を出す命令を書く(tmp_path):
    names = [f"医療機関名{n}" for n in range(25)]
    root = project(tmp_path, {"set": {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"]}, "why": "承認の前の受注だけを出すため",
                              "screen": ["受注番号 受注ヘッダ.受注番号", *(f"{n} 医療機関.医療機関名" for n in names)]})
    text = shown(root)
    head = text[:text.index("| 重さ |")]
    assert "理由を書いて外した項目: 25" in head and [n for n in names if f"「{n}」" in head] == names[:20]
    assert "ほか 5 件。全部は `uv run python tools/master_values.py`" in head
    out = subprocess.run([sys.executable, str(TOOL), "--root", str(root)], capture_output=True, text=True).stdout
    assert all(f"「{n}」" in out for n in names)


@pytest.mark.parametrize("more", [{"format": "コードと医療機関名を並べて出す", "screen": ["医療機関 受注ヘッダ.医療機関"]},
                                  {"screen": ["医療機関 受注ヘッダ.医療機関 入力", "受注日 受注ヘッダ.受注日", "医療機関名 医療機関.医療機関名"]}])
def test_一覧の命令は_書式の文と登録する所の項目も全部出す(tmp_path, more):
    root = project(tmp_path, {"set": {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"]}, **more})
    out = subprocess.run([sys.executable, str(TOOL), "--root", str(root)], capture_output=True, text=True).stdout
    assert "SC-01（受注一覧）「医療機関" in out


def test_止めていない項目が無ければ_何も足さない(tmp_path):
    assert shown(project(tmp_path, {})).startswith("| 重さ |")


def test_決めと出し方の組を総当たりにしても_指摘は決まりの表のとおり(tmp_path):
    """伝票とのつながり 3 × 決め 3 × 値の出どころ 2 × 登録中か 2 × 理由 2。期待は、道具と別に、下の 5 行で決める。"""
    near = {"自分": "受注明細.数量", "子": "返品.返品数量", "無関係": "預託在庫.預託数量"}
    settle = {"残す": {"受注明細.商品": SPEC["decisions"]["商品名を残す"]}, "今の値": {"受注明細.商品": SPEC["decisions"]["今の値"]}, "無し": {}}
    seen = set()
    for n, (link, decision, source, entry, why) in enumerate(itertools.product(near, settle, ("商品.商品名", "受注明細.商品名"), (False, True), (False, True))):
        rows = [f"数 {near[link]}", f"商品名 {source}"] + (["商品 受注明細.商品 入力"] if entry else [])
        root = project(tmp_path / str(n), {"set": settle[decision], "screen": rows} | ({"why": "承認の前だけを出すため"} if why else {}))
        linked = link != "無関係" or source.startswith("受注明細")
        want = []
        if decision == "残す" and source.startswith("商品") and linked:
            want = ["D34.外した"] if why else ["D34.登録中"] if entry else ["D34"]
        assert [i["rule"] for i in check(root) if i["code"] == "D34"] == want, (link, decision, source, entry, why)
        seen.add(tuple(want))
    assert n + 1 == 72 and len(seen) == 4


# ---------------------------------------------------------------- 重さ（前からある案件を止めない）
def levels(root, release) -> set[tuple[str, str]]:
    return {(i["rule"], i["level"]) for i in spec_check.run(root, release, False).items if i["code"] in ("D33", "D34")}


def test_決めの無い案件は_作業中も設計の凍結も_知らせるだけで止まらない(tmp_path):
    root = project(tmp_path, {"screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"]})
    assert levels(root, None) == levels(root, "spec") == {("D33", "info")}


@pytest.mark.parametrize("drop", ["D33", "D34."])
def test_重さの表が古いままの案件でも_知らせるだけの番号は止めない(tmp_path, drop):
    """表を案件で直していて新しい行が無いと、知らない番号は中として扱われ、凍結で止まる。知らせるだけの番号は、行が無くても知らせのままにする。"""
    table = (HERE.parents[1] / CHECK.TABLE).read_text(encoding="utf-8")
    old = "".join(x for x in table.splitlines(keepends=True) if not x.strip().startswith(drop))
    assert old != table
    root = project(tmp_path, {"set": {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"]}, "why": "承認の前だけを出すため",
                              "screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"]})
    (root / CHECK.TABLE).parent.mkdir(parents=True)
    (root / CHECK.TABLE).write_text(old, encoding="utf-8")
    assert levels(root, "spec") == {("D33", "info"), ("D34.外した", "info")}


def test_重さの表で_決めの無い所を高に上げた案件は_設計の凍結で止まる(tmp_path):
    table = yaml.safe_load((HERE.parents[1] / CHECK.TABLE).read_text(encoding="utf-8"))
    table["levels"]["D33"]["level"] = "高"
    root = project(tmp_path, {})
    dump(root, CHECK.TABLE, table)
    assert levels(root, "spec") == {("D33", "error")} and levels(root, None) == {("D33", "warn")}


def test_残すと決めた値の食い違いは_作業中は警告_設計の凍結で止まる(tmp_path):
    keep = {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"]}
    root = project(tmp_path, {"set": keep, "screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"]})
    assert ("D34", "warn") in levels(root, None) and ("D34", "error") in levels(root, "spec")
    root = project(tmp_path, {"set": keep, "screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"], "why": "承認の前だけを出すため"})
    assert levels(root, "spec") == {("D33", "info"), ("D34.外した", "info")}


# ---------------------------------------------------------------- ほかの検査・一覧
def test_残す先と書いた項目は_写しの理由を二重に書かなくてよい(tmp_path):
    def copied(root, decision=None):
        project(root, {})
        rel = f"{ENTITIES}/{NUMBER['受注ヘッダ']}.yaml"
        doc = yaml.safe_load((root / rel).read_text(encoding="utf-8"))
        doc["attributes"].append({"name": "納品先住所", "column": "destination_address", "type": "string(100)"})
        next(a for a in doc["attributes"] if a["name"] == "納品先").update({"master_values": decision} if decision else {})
        dump(root, rel, doc)
        rep = spec_check.Report()
        DS.check(spec_check.Repo(root, rep), rep)
        return [i["msg"] for i in rep.items if i["code"] == "D13" and "納品先住所" in i["msg"]]
    assert len(copied(tmp_path / "a")) == 1
    assert copied(tmp_path / "b", {"keep": ["住所"], "into": ["納品先住所"], "when": "受注が確定した時", "reason": "送った先を確かめるため"}) == []


def test_一覧は_全部の所の決めと_外した理由を出す(tmp_path):
    root = project(tmp_path, {"set": {"受注ヘッダ.医療機関": SPEC["decisions"]["名前を残す"], "利用者": SPEC["decisions"]["今の値"]},
                              "screen": ["受注番号 受注ヘッダ.受注番号", "医療機関名 医療機関.医療機関名"], "why": "承認の前だけを出すため"})
    r = subprocess.run([sys.executable, str(TOOL), "--root", str(root)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    rows = [x for x in r.stdout.splitlines() if x.startswith("| ")]
    for place in SPEC["places"]:
        entity, _, rest = place.partition(".")
        assert any(f"| {entity} | {rest.split(' →')[0]} |" in x for x in rows), place
    assert any("残す" in x and "受注が確定した時" in x and "売った相手" in x for x in rows)
    assert any("受付者" in x and "今の値" in x for x in rows)
    assert "まだ決めていない" in r.stdout and "承認の前だけを出すため" in r.stdout
