"""追加開発の始まりの小さい直し（依頼を台帳に起こす命令・雛形の基準の版・残す先の確かめ・影響の一覧の API と誤検出）。

仕様は specs/change_start.yaml で、表の 1 行が試験 1 件になる。案件は change_case.py の架空の販売管理。
"""
import os
import pathlib
import re
import signal
import subprocess
import sys

import change_file as CF
import change_log as CL
import pytest
import yaml
from anchor_case import git
from change_case import BODY, CR, LEDGER, approved, case, commit, dump, read, reflect, second, sign

HERE = pathlib.Path(__file__).resolve().parent
TOOL = HERE.parents[1] / "tools/change_log.py"
SPEC = yaml.safe_load((HERE / "specs/change_start.yaml").read_text(encoding="utf-8"))
ITEM = "specs/design/main/entities/EN-002.yaml"


def cases(key):
    return [pytest.param(x, id=x["id"]) for x in SPEC[key]]


def retag(root, tags) -> None:
    """案件にある凍結の版を、仕様の並びだけにする。"""
    for t in git(root, "tag", "-l").split():
        git(root, "tag", "-d", t)
    for t in tags:
        git(root, "tag", t)


def cli(root, *args):
    return subprocess.run([sys.executable, str(TOOL), *args, "--root", str(root)], capture_output=True, text=True)


# ---------------------------------------------------------------- 依頼を台帳に起こす
@pytest.mark.parametrize("spec", cases("add"))
def test_依頼を台帳に起こす(tmp_path, spec):
    root = case(tmp_path, ledger=bool(spec.get("have")), file=False)
    retag(root, spec["tags"])
    was = (root / LEDGER).read_text(encoding="utf-8") if spec.get("have") else None
    r = cli(root, "add", *[x for k, v in spec["args"].items() for x in (f"--{k}", str(v))])
    if "say" in spec:
        assert r.returncode == 2 and spec["say"] in r.stderr and not (root / LEDGER).exists(), r.stderr
        return
    assert r.returncode == 0, r.stderr
    rows = CL.load(root)
    assert {k: CL._s(rows[-1].get(k)) for k in spec["expect"]} == spec["expect"]
    assert rows[-1]["id"] in r.stdout and "draft --cr" in r.stdout
    if was:
        assert len(rows) == 2 and (root / LEDGER).read_text(encoding="utf-8").startswith(was.rstrip("\n"))
    assert not [m for lv, c, m in CL.check_items(root) if lv == "error"]


def test_起こした件は_そのまま雛形を作れる(tmp_path):
    root = case(tmp_path, ledger=False, file=False)
    assert cli(root, "add", "--title", "決まりを足す", "--by", "営業事務", "--content", "c", "--reason", "r", "--kind", "変更").returncode == 0
    r = cli(root, "draft", "--cr", "CR-001", "--at", "FN-001:rules:2")
    assert r.returncode == 0 and (root / CR).exists(), r.stderr


def start_add(root, n):
    return subprocess.Popen([sys.executable, str(TOOL), "add", "--root", str(root), "--title", f"依頼 {n}", "--by", "営業事務", "--content", "c", "--reason", "r", "--kind", "変更"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_同時に起こしても_1_件も消えず_番号も重ならない(tmp_path):
    root = case(tmp_path, file=False)
    runs = [start_add(root, n) for n in range(6)]
    said = [p.communicate()[0] for p in runs]
    assert [p.returncode for p in runs] == [0] * 6
    rows = read(root, LEDGER)["items"]
    assert [r["id"] for r in rows] == [f"CR-{n:03d}" for n in range(1, 8)]
    assert {r["title"] for r in rows[1:]} == {f"依頼 {n}" for n in range(6)}
    assert {re.search(r"CR-\d+", x).group() for x in said} == {r["id"] for r in rows[1:]}
    assert [p.name for p in (root / LEDGER).parent.iterdir() if "changes" in p.name] == ["changes.yaml"]      # 鍵と書きかけを残さない


def test_書いている途中で強制終了しても_次が打て_Git_に入る所に何も残らない(tmp_path):
    root = case(tmp_path, file=False)
    code = (f"import sys, os, signal, pathlib; sys.path.insert(0, {str(TOOL.parent)!r}); import change_log as CL\n"
            "with CL.locked(pathlib.Path(sys.argv[1])): os.kill(os.getpid(), signal.SIGKILL)")
    assert subprocess.run([sys.executable, "-c", code, str(root)]).returncode == -signal.SIGKILL
    p = start_add(root, 1)
    assert p.communicate(timeout=10) and p.returncode == 0
    assert [r["id"] for r in read(root, LEDGER)["items"]] == ["CR-001", "CR-002"]
    assert [x.name for x in (root / LEDGER).parent.iterdir() if "changes" in x.name] == ["changes.yaml"]
    assert ".claude" not in git(root, "status", "--porcelain", "-uall")      # 案件の .gitignore に .claude/state/ が無くても、commit に混ざらない


@pytest.mark.parametrize("age, ok", [(3600, True), (0, False)])
def test_OS_の鍵が無い機械では_古い鍵だけを外して続ける(tmp_path, monkeypatch, age, ok):
    root = case(tmp_path, file=False)
    monkeypatch.setattr(CL, "fcntl", None)
    with CL.locked(root):
        held = [p for p in (root / ".claude/state").rglob("*") if p.is_file() and p.name != ".gitignore"]
    assert len(held) == 1 and not held[0].exists()
    held[0].write_text("")
    os.utime(held[0], (held[0].stat().st_atime - age, held[0].stat().st_mtime - age))
    if ok:
        with CL.locked(root, wait=1):
            pass
    else:
        with pytest.raises(ValueError, match="ほかの処理が書いている"), CL.locked(root, wait=0.2):
            pass


def test_形の違う台帳に_起票の案を足すときも_1_文で断る(tmp_path):
    root = case(tmp_path, ledger=False, file=False)
    dump(root, LEDGER, {"rows": [{"id": "CR-001"}]})
    dump(root, CL.INQUIRIES, {"items": [{"id": "Q-001", "question": "返品も画面で受けるか", "scope_change": True, "answer": {"text": "受ける", "by": "営業", "answered_on": "2027-01-04"}}]})
    r = subprocess.run([sys.executable, str(TOOL), "draft", "--apply", "--root", str(root)], capture_output=True, text=True)
    assert r.returncode == 2 and "台帳の形" in r.stderr and "Traceback" not in r.stderr and len(r.stderr.strip().splitlines()) == 1


ADD = dict(title="定期の注文", by="営業事務", content="c", reason="r", kind="変更")


@pytest.mark.parametrize("text", ["items: {CR-001: {title: 前の件}}\n", "- {id: CR-001, title: 前の件}\n", "rows:\n  - {id: CR-001, title: 前の件}\n",
                                  "items:\n  - 前の件\n", "items: 前の件\n"])
def test_形の違う台帳は_書き換えずに断る(tmp_path, text):
    root = case(tmp_path, ledger=False, file=False)
    (root / LEDGER).parent.mkdir(parents=True, exist_ok=True)
    (root / LEDGER).write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="台帳の形"):
        CL.add(root, **ADD)
    assert (root / LEDGER).read_text(encoding="utf-8") == text


@pytest.mark.parametrize("items", ["items: []   # まだ無い\n", "items:\n", "items: []\n"])
def test_件の無い台帳は_注記とほかの欄を残して足す(tmp_path, items):
    root = case(tmp_path, ledger=False, file=False)
    (root / LEDGER).parent.mkdir(parents=True, exist_ok=True)
    (root / LEDGER).write_text(f"# 社内の注記\nmeta: {{title: 私たちの台帳}}\n{items}note: 後ろの欄\n", encoding="utf-8")
    CL.add(root, **ADD)
    text = (root / LEDGER).read_text(encoding="utf-8")
    got = yaml.safe_load(text)
    assert got["meta"] == {"title": "私たちの台帳"} and got["note"] == "後ろの欄" and [r["id"] for r in got["items"]] == ["CR-001"]
    assert "# 社内の注記" in text and ("# まだ無い" in text) == ("まだ無い" in items)


def test_台帳に無い中身のファイルの番号は使わない(tmp_path):
    root = case(tmp_path, ledger=False)
    assert CL.add(root, **ADD)["id"] == "CR-002"


def test_理由の無い依頼は_起こしたことと一緒に_理由が無いと言う(tmp_path):
    root = case(tmp_path, file=False)
    r = subprocess.run([sys.executable, str(TOOL), "add", "--root", str(root), "--title", "x", "--by", "a", "--content", "c", "--kind", "変更"], capture_output=True, text=True)
    assert r.returncode == 0 and "理由が無い" in r.stdout


# ---------------------------------------------------------------- 雛形の基準の版
@pytest.mark.parametrize("spec", cases("base"))
def test_雛形の基準の版(tmp_path, spec):
    root = case(tmp_path, file=False)
    retag(root, spec["tags"])
    CF.draft(root, "CR-001", ["FN-001:rules:2"])
    want = git(root, "rev-parse", "--short", "HEAD") if spec["expect"] == "commit" else spec["expect"]
    assert str(read(root, CR)["base"]) == want


# ---------------------------------------------------------------- 残す先が、そのマスタを指しているか
@pytest.mark.parametrize("spec", cases("reach"))
def test_残す先はそのマスタを指している(tmp_path, spec):
    at = spec.get("at", "EN-009")
    keep = {**BODY["master_values"][0], "at": at, "into": ["確定時の商品名"]}
    add = [{"at": at, "field": "attributes", "after": "商品"}] if spec.get("adds") else []
    root = case(tmp_path, body={"master_values": [keep], "changes": [*BODY["changes"], *add]})
    if "entity" in spec:
        dump(root, "specs/design/main/entities/EN-009.yaml", {"id": at, "table": "t9", "kind": "トランザクション", **spec["entity"]})
    if spec.get("bare"):
        doc = read(root, ITEM)
        dump(root, ITEM, doc | {"attributes": [{k: v for k, v in a.items() if k != "pk"} for a in doc["attributes"]]})
    if "other" in spec:
        commit(root, "起票", main=True)
        second(root, changes=[{"at": at, "field": "attributes", "after": spec.get("text", "商品")}], acceptance=BODY["acceptance"])
        if spec["other"] == "承認":
            approved(root, cid="CR-002")
    found = [x for x in CF.check(root) if "指していない" in x[3] and x[3].startswith("CR-001")]
    assert {(lv, c) for lv, c, *_ in found} <= {("warn", "CH10.残す先")}      # 前の版で通っていた依頼を、急に止めない
    got = [m for *_, m in found]
    assert bool(got) is not spec["ok"], got
    assert all("商品" in m and spec["entity"]["name"] in m for m in got)


FAULTS = {      # main に前からある、承認の前の変更の中身の誤りと知らせ
    "残す先がマスタを指していない": {"master_values": [{**BODY["master_values"][0], "at": "EN-009", "into": ["確定時の商品名"]}]},
    "変えない所の番号が無い": {"unchanged": [{"at": ["SC-99"], "reason": "r"}]},
    "残す先の項目の名前が無い": {"master_values": [{k: v for k, v in BODY["master_values"][0].items() if k != "into"}]},
}


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("release", [None, "spec"])
def test_1_つの誤りや知らせの後も_承認の前の文が原本に入ったことを止める(tmp_path, fault, release):
    """前からある誤りを知らせて終わると、承認の無い文が、そのまま凍結を通る。"""
    root = case(tmp_path, body=FAULTS[fault])
    dump(root, "specs/design/main/entities/EN-009.yaml", {"id": "EN-009", "name": "営業日カレンダー", "table": "t9", "kind": "トランザクション",
                                                          "attributes": [{"name": "日付", "column": "calendar_date", "pk": True}]})
    commit(root, "起票", main=True)
    assert not [x for x in CF.check(root, release) if x[0] == "error"]
    reflect(root, only=1)
    assert ("error", "CH11") in {(lv, c) for lv, c, *_ in CF.check(root, release)}


def test_残す先の知らせは_重さの表にある():
    levels = yaml.safe_load((HERE.parents[1] / "templates/standards/check-levels.yaml").read_text(encoding="utf-8"))["levels"]
    assert levels["CH10.残す先"]["level"] == "中"


# ---------------------------------------------------------------- 読点で切れた値
@pytest.mark.parametrize("spec", cases("cut"))
def test_読点で切れた値を_黙って受けない(tmp_path, spec):
    """切れた理由のまま承認を受けると、承認の後は直せず、発注元の台帳にも切れた文が出る。"""
    root = case(tmp_path, body={"master_values": []})
    p = root / CR
    text = p.read_text(encoding="utf-8")
    assert text.count("master_values: []\n") == 1
    p.write_text(text.replace("master_values: []\n", f"master_values:\n  - {spec['row']}\n"), encoding="utf-8")
    commit(root, "起票", main=True)
    got = [m for lv, c, _, m in CF.check(root) if lv == "error" or c == "CH10"]
    if not spec["say"]:
        assert got == []
        return
    assert [m for m in got if spec["say"] in m and "引用符" in m], got
    with pytest.raises(ValueError, match="引用符"):
        sign(root)


# ---------------------------------------------------------------- 影響の一覧
def unit_case(tmp_path, field=None):
    """商品に最小単位、受注明細に数量、つながりの無い預託在庫を足し、最小単位を受注明細に残す変更にした案件。"""
    values = [{"at": "EN-001", "fk": "商品", "keep": ["商品名", "最小単位"], "into": ["確定時の商品名", "確定時の単位"], "when": "w", "reason": "r"}]
    root = case(tmp_path, body={"master_values": values, "unchanged": []})
    p = root / ITEM
    p.write_text(p.read_text(encoding="utf-8") + "  - {name: 最小単位, column: unit, type: string(10)}\n", encoding="utf-8")
    dump(root, "specs/design/main/entities/EN-008.yaml", {"id": "EN-008", "name": "預託在庫", "table": "consigned_stock", "kind": "トランザクション", "attributes": [
        {"name": "商品", "column": "product_code", "pk": True, "fk": "EN-002.product_code"}, {"name": "預託数量", "column": "quantity"}]})
    rel = "docs/02-design/02-screens/reports.yaml"
    doc = read(root, rel)
    doc["items"][0]["fields"] = [{"name": "受注番号", "maps_to": "受注明細.受注番号"}] + ([field] if field else [])
    dump(root, rel, doc)
    return root


@pytest.mark.parametrize("spec", cases("values"))
def test_影響の一覧は_残す先とつながる項目だけを_残した値から出すと言う(tmp_path, spec):
    root = unit_case(tmp_path, spec["field"])
    got = [what for kind, names, what in CF.effects(root, read(root, CR)) if kind == "帳票" and "受注の一覧表" in names]
    assert any("最小単位を、残した値から出す" in x for x in got) is spec["hit"], got


def test_影響の一覧に_今のマスタの値を返す_API_の操作が名前で出る(tmp_path):
    root = unit_case(tmp_path)
    prop = lambda to: {"type": "string", "title": to.split(".")[1], "x-maps-to": to}   # noqa: E731
    body = lambda *to: {"content": {"application/json": {"schema": {"type": "object", "properties": {f"p{k}": prop(x) for k, x in enumerate(to)}}}}}   # noqa: E731
    shared = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}}}
    op = lambda i, name, ok: {"x-id": i, "summary": name, "responses": {"200": ok, "400": body("受注明細.受注番号", "商品.商品名")}}   # noqa: E731
    dump(root, "specs/design/main/openapi.yaml", {"openapi": "3.1.0", "components": {"schemas": {"Order": body("受注明細.受注番号", "商品.商品名")["content"]["application/json"]["schema"]}},
                                                  "paths": {"/a": {"get": op("API-001", "受注照会", shared)}, "/b": {"get": op("API-002", "商品照会", body("商品.商品名"))},
                                                            "/c": {"get": op("API-003", "受注の件数", body("受注明細.受注番号"))}}})
    doc = read(root, CR)
    assert [(names, what) for kind, names, what in CF.effects(root, doc) if kind == CF.API] == [(["受注照会"], "商品名を、残した値から返す")]
    assert "受注照会 — 商品名を、残した値から返す" in CF.show(root, "CR-001")
    doc["unchanged"] = [{"at": ["API-001"], "reason": "確定の前に使う"}]
    assert [x for x in CF.effects(root, doc) if x[0].startswith(CF.API)] == [(f"{CF.API}（変わらない）", ["受注照会"], "確定の前に使う")]
