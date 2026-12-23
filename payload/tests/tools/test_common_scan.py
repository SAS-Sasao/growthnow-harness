"""共通の候補の数えと画面の型・共通部品（tools/common_scan.py）: 検査 UI1〜UI12・採否の記録・使う画面・文書の章。"""
import pathlib

import yaml

import common_scan
import design_books as DB
import spec_check
import test_spec_check as T

ROOT = pathlib.Path(__file__).resolve().parents[2]
STD = yaml.safe_load((ROOT / "templates/standards/ui-parts.yaml").read_text(encoding="utf-8"))
UIP = "docs/02-design/02-screens/ui-parts.yaml"
SCREENS = "docs/02-design/02-screens/screens.yaml"
SD = "specs/design/main/screens"
CC = "docs/02-design/common-candidates.yaml"
# 点検表の項目は採否を書いた状態にする（画面と API の数えの UI10 だけを見るため）
DECIDED = [{"id": f"CC-{900 + i}", "key": f"list:{c['key']}", "decision": "採らない", "reason": "この案件には無い"}
           for i, c in enumerate(common_scan.checkpoints())]


def screen(sid, **kw) -> dict:
    d = {"id": sid, "purpose": "受注を探す", "pattern": "PT-01",
         "layout": {"areas": [{"name": "見出し", "items": ["画面の名前"]}, {"name": "検索条件", "items": ["受注日"]},
                              {"name": "一覧", "items": ["受注番号"]}, {"name": "操作", "items": ["メニューに戻る"]}]},
         "fields": [{"name": "受注番号", "io": "表示", "type": "string(12)", "maps_to": "受注ヘッダ.受注番号"}],
         "search": [{"name": "受注日", "kind": "範囲", "maps_to": "受注ヘッダ.受注日", "type": "date"}],
         "list": {"columns": ["受注番号", "受注日"], "sort": [{"by": "受注日", "order": "降順"}], "sortable": ["受注日"]},
         "actions": [{"label": "受注を登録", "kind": "主"}, {"label": "メニューに戻る", "kind": "戻る"}],
         "events": [{"trigger": "画面を開く", "action": "探す", "api": "API-001", "message": "MSG-C10"}],
         "messages": [{"ref": "MSG-C10", "vars": {"対象": "受注"}}]}
    d.update(kw)
    return {k: v for k, v in d.items() if v is not None}


def openapi(codes=(), params=("page", "size", "sort"), enum=("order_date",), maps=True) -> dict:
    ps = [{"$ref": f"#/components/parameters/{n}"} for n in params]
    comp = {n: {"name": n, "in": "query", "schema": {"type": "string"}} for n in ("page", "size", "sort")}
    comp["sort"]["schema"] = {"type": "string", "enum": [e for v in enum for e in (v, "-" + v)]}
    if maps:
        comp["sort"]["x-enum-maps-to"] = {"order_date": "受注ヘッダ.受注日"}
    return {"openapi": "3.1.0", "components": {"parameters": comp},
            "paths": {"/orders": {"get": {"x-id": "API-001", "x-fn": ["FN-001"], "parameters": ps,
                                          "x-error-codes": list(codes)}}}}


ENT = {"id": "EN-001", "name": "受注ヘッダ", "table": "order_header",
       "attributes": [{"name": "受注番号", "column": "order_no", "type": "string(12)", "pk": True},
                      {"name": "受注日", "column": "order_date", "type": "date"},
                      {"name": "状態", "column": "status", "type": "enum(登録,確定,取り消し)"}]}


def dump(v) -> str:
    return yaml.safe_dump(v, allow_unicode=True, sort_keys=False, width=1000)


def project(tmp, screens: dict | None = None, ui: dict | None = STD, api=None, extra: dict | None = None):
    screens = screens or {"SC-01": screen("SC-01")}
    files = {SCREENS: dump({"meta": {"renders_to": [{"doc": "DOC-D13", "part": "2"}]},
                            "items": [{"id": sid, "name": f"受注一覧{sid}", "fn": ["FN-001"], "next": []} for sid in screens]}),
             "specs/design/main/entities/EN-001.yaml": dump(ENT),
             "specs/design/main/openapi.yaml": dump(api or openapi()),
             CC: dump({"items": DECIDED})}
    files |= {f"{SD}/{sid}.yaml": dump(d) for sid, d in screens.items()}
    if ui is not None:
        files[UIP] = dump(ui)
    files |= extra or {}
    tmp.mkdir(parents=True, exist_ok=True)
    return T.make(tmp, files)


def found(root, code, level=None, release=None):
    rep = spec_check.run(root, release, False)
    return [i["msg"] for i in rep.items if i["code"] == code and (level is None or i["level"] == level)]


def test_雛形は型12と部品14を持ち_型が指す部品がそろう():
    ui = common_scan.UI(STD)
    assert (len(ui.patterns), len(ui.parts)) == (12, 14)
    assert all(p in ui.parts for q in ui.patterns.values() for p in q["parts"])
    assert set(STD["common_codes"]) <= set(ui.by_code) | {"RESULT_LIMIT_OVER"}
    assert set(common_scan.checklist()) == {p["name"] for p in ui.patterns.values()}


def test_そろった画面は_UI_の警告が出ない(tmp_path):
    root = project(tmp_path, api=openapi(codes=["FORBIDDEN", "UNAUTHENTICATED", "RESULT_LIMIT_OVER"]))
    rep = spec_check.run(root, None, False)
    assert [(i["code"], i["msg"]) for i in rep.items if i["code"].startswith("UI")] == []


def test_UI1_原本が無ければ_先に_1_人が決めるように知らせる(tmp_path):
    msgs = found(project(tmp_path, ui=None), "UI1")
    assert msgs and "1 人が決める" in msgs[0]


def test_UI1_型が無い_知らない型_型に無い区画と口(tmp_path):
    root = project(tmp_path, {
        "SC-01": screen("SC-01", pattern=None),
        "SC-02": screen("SC-02", pattern="PT-99"),
        "SC-03": screen("SC-03", layout={"areas": [{"name": "見出し", "items": []}, {"name": "ボタン", "items": []}]}),
        "SC-04": screen("SC-04", slots={"detail": "中身"})})
    msgs = " ".join(found(root, "UI1"))
    assert "SC-01 に型（pattern）が無い" in msgs and "PT-99" in msgs and "区画 ボタン" in msgs and "差し込む口 detail" in msgs


def test_UI1_slots_に入れた区画は通り_型に要る部品の欠けは知らせる(tmp_path):
    ui = {**STD, "patterns": [dict(STD["patterns"][0], parts=["PA-02"])] + STD["patterns"][1:]}
    root = project(tmp_path, {"SC-01": screen("SC-01", slots={"extra": "注意書き"},
                                              layout={"areas": [{"name": "注意書き", "items": []}]})}, ui=ui)
    msgs = found(root, "UI1")
    assert len(msgs) == 1 and "要る部品が無い" in msgs[0] and "操作の帯" in msgs[0]


def test_UI2_共通の場面に文言を書くと知らせ_own_の理由があれば通る(tmp_path):
    lit = [{"id": "MSG-01", "kind": "情報", "text": "該当する受注はありません", "when": "探した結果が 0 件"},
           {"id": "MSG-02", "kind": "エラー", "text": "先に直されました", "when": "版が合わない（VERSION_CONFLICT）"},
           {"id": "MSG-03", "kind": "エラー", "text": "混み合っています。もう一度操作してください", "when": "行が取れない"},
           {"id": "MSG-04", "kind": "情報", "text": "行は 10 件まで", "when": "10 件を超えた"},
           {"id": "MSG-05", "kind": "情報", "text": "条件に合う受注はありません", "when": "0 件", "own": "受注だけの案内を添える"},
           {"id": "MSG-06", "kind": "エラー", "text": "数量は 1 以上で入れてください", "when": "VALIDATION_ERROR"}]   # 欄ごとの文言でよい
    msgs = found(project(tmp_path, {"SC-01": screen("SC-01", messages=lit, events=[])}), "UI2")
    assert [m.split(" の ")[1].split(" ")[0] for m in msgs] == ["MSG-01", "MSG-02", "MSG-03"]
    assert "MSG-C10" in msgs[0] and "MSG-C01" in msgs[1] and "MSG-C02" in msgs[2]


def test_UI2_無い共通メッセージを指すとエラー_ref_は_D4_の参照先にもなる(tmp_path):
    root = project(tmp_path, {"SC-01": screen("SC-01", messages=[{"ref": "MSG-C99"}],
                                              events=[{"trigger": "開く", "action": "探す", "api": "API-001", "message": "MSG-C99"}])})
    assert any("MSG-C99" in m for m in found(root, "UI2", "error"))
    assert found(root, "D4", "error") == []


def test_UI3_件数は型の既定でよく_API_の引数と並べ替えてよい列を照らす(tmp_path):
    assert found(project(tmp_path / "a"), "UI3") == []   # page を書かなくても型の既定の 1,000 件
    root = project(tmp_path / "b", {"SC-01": screen("SC-01", list={"columns": ["受注番号"], "sortable": ["受注番号"]})},
                   api=openapi(params=("page",)), ui={**STD, "parts": [dict(p, defaults={}) if p["id"] == "PA-02" else p for p in STD["parts"]]})
    msgs = " ".join(found(root, "UI3"))
    assert "page.max" in msgs and "page・size・sort" in msgs and "enum" in msgs


def test_UI3_sortable_の列が_API_の列挙に無い(tmp_path):
    root = project(tmp_path, api=openapi(maps=False))
    assert any("受注日" in m and "enum" in m for m in found(root, "UI3"))


def test_UI4_呼ぶ_API_の共通のエラーは_型の部品か画面で扱う(tmp_path):
    api = openapi(codes=["DUPLICATE_REQUEST", "FORBIDDEN"])
    ui = {**STD, "patterns": [dict(STD["patterns"][0], parts=["PA-01", "PA-02", "PA-03", "PA-07", "PA-11", "PA-12"])] + STD["patterns"][1:]}
    msgs = found(project(tmp_path / "a", api=api, ui=ui), "UI4")   # PA-08（同時の操作）が無いので DUPLICATE_REQUEST の扱いが無い
    assert len(msgs) == 1 and "DUPLICATE_REQUEST" in msgs[0] and "FORBIDDEN" not in msgs[0]
    ok = screen("SC-01", messages=[{"ref": "MSG-C10"}, {"ref": "MSG-C03"}])
    assert found(project(tmp_path / "b", {"SC-01": ok}, api=api, ui=ui), "UI4") == []


def test_UI5_操作の帯_取り返せない操作の確認_主は_1_つ(tmp_path):
    root = project(tmp_path, {
        "SC-01": screen("SC-01", actions=None),
        "SC-02": screen("SC-02", actions=[{"label": "受注を取り消す", "kind": "取り返せない"}, {"label": "登録", "kind": "主"},
                                          {"label": "承認", "kind": "主"}, {"label": "印刷", "kind": "補助"}]),
        "SC-03": screen("SC-03", actions=[{"label": "受注を取り消す", "kind": "取り返せない", "confirm": "MSG-C11"}])})
    msgs = " ".join(found(root, "UI5"))
    assert "SC-01 に操作の帯の操作" in msgs and "確認のメッセージ" in msgs and "主の操作が 2 つ" in msgs and "「印刷」" in msgs
    assert "SC-03" not in msgs


def test_UI6_差し込みの書き方をそろえる(tmp_path):
    root = project(tmp_path, {"SC-01": screen("SC-01", messages=[{"id": "MSG-01", "kind": "完了", "text": "受注＜受注番号＞を登録しました",
                                                                 "when": "登録できた"}, {"ref": "MSG-C10"}])})
    assert any("MSG-01" in m for m in found(root, "UI6"))


def test_UI7_区分の値の写しのずれを知らせ_type_enum_だけなら通る(tmp_path):
    def with_enum(t, **kw):
        return screen("SC-01", search=[{"name": "状態", "kind": "複数選択", "maps_to": "受注ヘッダ.状態", "type": t, **kw},
                                       {"name": "受注日", "kind": "範囲", "maps_to": "受注ヘッダ.受注日", "type": "date"}])
    assert found(project(tmp_path / "a", {"SC-01": with_enum("enum(登録,確定,取り消し)")}), "UI7") == []
    assert found(project(tmp_path / "b", {"SC-01": with_enum("enum")}), "UI7") == []
    assert found(project(tmp_path / "c", {"SC-01": with_enum("enum(登録,確定)", subset="探せるのは有効なものだけ")}), "UI7") == []
    msg = found(project(tmp_path / "d", {"SC-01": with_enum("enum(登録,確定した)")}), "UI7")[0]
    assert "確定した" in msg and "取り消し" in msg


def test_UI8_戻ると語尾の言い方(tmp_path):
    root = project(tmp_path, {"SC-01": screen("SC-01", actions=[{"label": "受注を登録する", "kind": "主"},
                                                                {"label": "受注照会へ戻る", "kind": "戻る"}])})
    msgs = " ".join(found(root, "UI8"))
    assert "受注を登録" in msgs and "受注照会へ戻る" in msgs


def _three(text_by_sid):
    return {sid: screen(sid, events=[], messages=[{"id": "MSG-01", "kind": "エラー", "text": text, "when": "CREDIT_OVER"}])
            for sid, text in text_by_sid.items()}


CREDIT = {"SC-01": "与信を超えています", "SC-02": "与信の上限を超えました", "SC-03": "与信が足りません"}


def _decide(root, key, **row):
    doc = yaml.safe_load((root / CC).read_text(encoding="utf-8"))
    item = next(x for x in doc["items"] if x["key"] == key)
    item.update(row)
    (root / CC).write_text(dump(doc), encoding="utf-8")


def _cli(argv, capsys):
    import sys
    old, sys.argv = sys.argv, ["common_scan.py", *argv]
    try:
        assert common_scan.main() == 0
    finally:
        sys.argv = old
    return capsys.readouterr().out


def test_点検表は画面の型と部品のほかの共通を挙げ_候補に入る(tmp_path):
    keys = [c["key"] for c in common_scan.checkpoints()]
    assert len(keys) == len(set(keys)) and {"list-api", "batch-frame", "report-frame", "test-data"} <= set(keys)
    msg = found(project(tmp_path, extra={CC: dump({"items": []})}), "UI10")[0]
    assert f"{len(keys)} 件" in msg and "list:" in msg


def test_scan_は候補と採否の記録を作り_採否の欄は作り直しても消えない(tmp_path, capsys):
    root = project(tmp_path, _three(CREDIT))
    out = _cli(["scan", "--root", str(root)], capsys)
    assert "message:CREDIT_OVER" in out and "仮" in out
    text = (root / CC).read_text(encoding="utf-8")
    assert "客先に出さない" in text and "仮の値" in text
    rows = {r["key"]: r for r in yaml.safe_load(text)["items"]}
    cid = rows["message:CREDIT_OVER"]["id"]
    assert rows["message:CREDIT_OVER"]["where"] == ["SC-01", "SC-02", "SC-03"] and rows["message:CREDIT_OVER"]["decision"] == ""
    assert rows["list:list-api"]["id"] == "CC-900"   # 前からある行の ID は変えない
    _decide(root, "message:CREDIT_OVER", decision="採らない", reason="確認の順が画面で違う")
    _cli(["scan", "--root", str(root)], capsys)
    again = {r["key"]: r for r in yaml.safe_load((root / CC).read_text(encoding="utf-8"))["items"]}
    assert (again["message:CREDIT_OVER"]["id"], again["message:CREDIT_OVER"]["reason"]) == (cid, "確認の順が画面で違う")


def test_数えに出なくなった候補は_採否があれば記録に残り_無ければ落ちる():
    ui = common_scan.UI(STD)
    recorded = {"items": [{"id": "CC-001", "key": "back", "decision": "採る", "to": "ui-parts.yaml#wording"},
                          {"id": "CC-002", "key": "format", "decision": ""}]}
    rows = common_scan.merge([], ui, recorded)
    assert [(r["id"], r["gone"]) for r in rows] == [("CC-001", True)]


def test_部品の原本にある共通の文言の候補は_道具が採るを入れる():
    screens = {sid: screen(sid, messages=[{"id": "MSG-01", "kind": "エラー", "text": t, "when": "VERSION_CONFLICT"}])
               for sid, t in CREDIT.items()}
    ui = common_scan.UI(STD)
    row = next(r for r in common_scan.merge(common_scan.candidates(screens, ui), ui, None) if r["key"] == "message:VERSION_CONFLICT")
    assert (row["decision"], row["to"]) == ("採る", "ui-parts.yaml#MSG-C01")


def test_UI10_採否が無いと知らせ_理由と行き先を確かめる(tmp_path, capsys):
    root = project(tmp_path, _three(CREDIT))
    msg = found(root, "UI10")[0]
    assert "message:CREDIT_OVER" in msg
    _cli(["scan", "--root", str(root)], capsys)
    for r in yaml.safe_load((root / CC).read_text(encoding="utf-8"))["items"]:
        if not r["decision"]:
            _decide(root, r["key"], decision="採らない", reason="画面ごとに違う")
    assert found(root, "UI10") == []
    _decide(root, "message:CREDIT_OVER", decision="採らない", reason="")
    assert any("理由" in m for m in found(root, "UI10"))
    _decide(root, "message:CREDIT_OVER", decision="採る", to="ui-parts.yaml#MSG-C77", reason="")
    assert any("MSG-C77" in m for m in found(root, "UI10"))
    _decide(root, "message:CREDIT_OVER", decision="採る", to="ui-parts.yaml#MSG-C01")
    assert found(root, "UI10") == []
    _decide(root, "message:CREDIT_OVER", decision="あとで")
    assert any("あとで" in m for m in found(root, "UI10"))


def test_UI10_は設計の承認で残す理由が要り_閾値は記録の値で変えられる(tmp_path):
    assert found(project(tmp_path / "a", _three(CREDIT)), "UI10", "error", release="spec")
    root = project(tmp_path / "b", _three(CREDIT), extra={CC: dump({"meta": {"threshold": 4}, "items": DECIDED})})
    assert found(root, "UI10") == []


def test_API_の繰り返しを数える():
    def op(i):
        total = "total" if i < 3 else "count"
        body = {"type": "object", "properties": {"items": {"type": "array"}, total: {"type": "integer"}}}
        return {"x-id": f"API-00{i}", "parameters": [{"name": "page", "in": "query"}, {"name": "customer", "in": "query"}],
                "x-error-codes": ["FORBIDDEN", "LOCK_TIMEOUT"],
                "responses": {"200": {"content": {"application/json": {"schema": body}}}}}
    api = {"paths": {f"/x{i}": {"get": op(i)} for i in (1, 2, 3)}}
    got = {c["key"]: c for c in common_scan.count_api({}, common_scan.UI(STD), api, 3)}
    assert set(got) == {"api:param:page", "api:shape", "api:codes:FORBIDDEN+LOCK_TIMEOUT", "api:no-maps-to"}
    assert got["api:param:page"]["where"] == ["API-001", "API-002", "API-003"]
    assert common_scan.count_api({}, common_scan.UI(STD), api, 4) == []
    every = common_scan.candidates({}, common_scan.UI(STD), api)
    assert [c["key"] for c in every if c["layer"] == "API" and c["kind"] != "点検表"] == sorted(got, key=lambda k: (got[k]["kind"], -len(got[k]["where"]), k))


def test_繰り返しを数えて候補を出し_部品とメッセージを使う画面を引ける(tmp_path, capsys):
    screens = {sid: screen(sid, layout={"areas": [{"name": "見出し", "items": [back]}]}) for sid, back in
               (("SC-01", "メニューに戻る"), ("SC-02", "メニューへ戻る"), ("SC-03", "一覧へ戻る"))}
    root = project(tmp_path, screens, api=openapi(codes=["VERSION_CONFLICT"]))
    scr, ui_doc, api, _ents, _cc = common_scan.load(root)
    keys = {c["key"]: c for c in common_scan.candidates(scr, common_scan.UI(ui_doc), api)}
    assert len(keys["areas:見出し"]["where"]) == 3 and len(keys["back"]["where"]) == 3 and len(keys["search:受注日（範囲）"]["where"]) == 3
    assert not any(k.startswith("message:") for k in keys)   # ref で指した分は候補に出ない
    rows = {r["id"]: r for r in common_scan.uses(scr, STD, api)}
    assert rows["PT-01"]["screens"] == ["SC-01", "SC-02", "SC-03"] and rows["PA-02"]["apis"] == ["API-001"]
    assert rows["MSG-C10"]["screens"] == ["SC-01", "SC-02", "SC-03"] and rows["MSG-C07"]["screens"] == []
    assert rows["MSG-C01"]["screens"] == ["SC-01", "SC-02", "SC-03"]   # 型の既定の扱いと API が返すコードから
    assert _cli(["uses", "PT-01", "--root", str(root)], capsys).count("SC-01") == 1


def test_明細の配列を持つ詳細の応答は_一覧の形に数えず_区分の値の写しは_1_件にまとめる():
    def get(i, props, params=()):
        return {"get": {"x-id": f"API-00{i}", "parameters": [{"name": n, "in": "query"} for n in params],
                        "responses": {"200": {"content": {"application/json": {"schema": {"type": "object", "properties": props}}}}}}}
    lst = {"items": {"type": "array"}, "total": {"type": "integer"}}
    api = {"paths": {f"/l{i}": get(i, lst, ["page"]) for i in (1, 2, 3)} | {
        f"/d{i}": get(i, {"no": {"type": "string"}, "lines": {"type": "array"}}) for i in (4, 5)}}
    assert "api:shape" not in {c["key"] for c in common_scan.count_api({}, common_scan.UI(STD), api, 3)}
    copy = lambda ref: {"name": "x", "maps_to": ref, "type": "enum(a,b)"}
    screens = {sid: screen(sid, fields=[copy("受注ヘッダ.状態"), copy("受注ヘッダ.受け方")]) for sid in ("SC-01", "SC-02")}
    got = [c for c in common_scan.candidates(screens, common_scan.UI(STD)) if c["kind"] == "区分の値の写し"]
    assert [c["key"] for c in got] == ["enum"] and len(got[0]["variants"]) == 2 and got[0]["where"] == ["SC-01", "SC-02"]


def test_UI11_トークンは意味の名前で指し_文字と地の対比を確かめる(tmp_path):
    assert all(r["ratio"] >= r["min"] for r in common_scan.contrast_rows(common_scan.UI(STD)))
    assert abs(common_scan.contrast_ratio("#000000", "#FFFFFF") - 21) < 0.01
    assert any("tokens" in m for m in found(project(tmp_path / "a", ui={k: v for k, v in STD.items() if k != "tokens"}), "UI11"))
    bad = yaml.safe_load(dump(STD))
    bad["tokens"]["color"]["base"]["濃い灰"]["$value"] = "#B0B0B0"
    bad["tokens"]["color"]["role"]["注意"]["$value"] = "#8A5300"
    bad["tokens"]["color"]["role"]["完了"]["$value"] = "{color.base.無い色}"
    root = project(tmp_path / "b", ui=bad)
    msgs = " ".join(found(root, "UI11"))
    assert "補足の文字 と" in msgs and "足りない" in msgs and "color.role.注意 に値を直に" in msgs
    assert any("color.base.無い色" in m for m in found(root, "UI11", "error"))


def test_UI12_部品の使いやすさの決まりは_WCAG_の基準の番号で書く(tmp_path):
    parts = {p["id"]: dict(p) for p in STD["parts"]}
    assert all(r["sc"] in common_scan.WCAG_AA for p in parts.values() for r in p["a11y"])
    del parts["PA-01"]["a11y"]
    parts["PA-02"]["a11y"] = [{"sc": "9.9.9", "rule": "x"}]
    msgs = " ".join(found(project(tmp_path, ui={**STD, "parts": list(parts.values())}), "UI12"))
    assert "PA-01" in msgs and "9.9.9" in msgs


def test_D17_は型の既定の件数があれば一覧の件数を求めない(tmp_path):
    fns = {"docs/02-design/01-functions/functions.yaml": dump({"items": [{"id": "FN-001", "name": "受注照会", "br": ["BR-001"]}]})}
    root = project(tmp_path, extra=fns)
    assert not any("件数" in m for m in found(root, "D17"))
    root2 = project(tmp_path / "b", ui=None, extra=fns)
    assert any("件数" in m for m in found(root2, "D17"))


def _model(root):
    return DB.Model(root, yaml.safe_load(T.CATALOG.read_text(encoding="utf-8")), {})


def test_画面一覧の_3_章と_4_章に型と部品とメッセージが業務の言葉で出る(tmp_path):
    root = project(tmp_path, extra={SCREENS: dump({"meta": {"renders_to": [{"doc": "DOC-D13", "part": "2"}]},
                                                   "style": {"color": "地は生成り", "motion": "150ms 以内"},
                                                   "items": [{"id": "SC-01", "name": "受注照会", "fn": ["FN-001"], "next": []}]})})
    m = _model(root)
    design = DB.view_html(m, "ui_design", "DOC-D13.html")
    msgs = DB.view_html(m, "ui_messages", "DOC-D13.html")
    for word in ("画面の型", "共通部品", "書式", "見た目の方針", "検索と一覧", "操作の帯", "配色", "動き", "受注照会",
                 "色と寸法", "文字と地の対比", "満たす", "#1F2328", "WCAG 2.2 の 3.3.4"):
        assert word in design, word
    for word in ("ほかの人が先に変えました", "VERSION_CONFLICT", "受注照会"):
        assert word in msgs, word
    for key in ("rules", "defaults", "handles", "patterns", "color", "motion", "slots", "areas", "role", "base", "a11y", "$value"):
        assert f">{key}<" not in design and f">{key}<" not in msgs, key


def test_画面詳細設計書は共通メッセージの文言を引き_操作の帯の表を持つ(tmp_path):
    from openpyxl import load_workbook
    sc = screen("SC-01", messages=[{"ref": "MSG-C10", "vars": {"対象": "受注"}}],
                actions=[{"label": "受注を取り消す", "kind": "取り返せない", "confirm": "MSG-C11"}],
                fields=[{"name": "状態", "io": "表示", "type": "enum", "maps_to": "受注ヘッダ.状態"}])
    root = project(tmp_path, {"SC-01": sc})
    m = _model(root)
    d = next(x for x in m.catalog["documents"] if x["id"] == "DOC-D23")
    out = tmp_path / "out"
    DB.build_each(m, d, out, "2026-12-24", "v1", None, "")
    wb = load_workbook(str(next(out.rglob("*.xlsx"))))
    text = "\n".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
    assert "条件に合う受注はありません。" in text and "取り返せない" in text and "登録・確定・取り消し" in text
    assert "検索と一覧" in text


def test_画面一覧の_Excel_は章の番号とシートがそろう(tmp_path):
    root = project(tmp_path)
    m = _model(root)
    d = next(x for x in m.catalog["documents"] if x["id"] == "DOC-D13")
    path = tmp_path / "list.xlsx"
    assert DB.list_book(m, d, path, "list.xlsx", "2026-12-24", "v1") == []
    from openpyxl import load_workbook
    names = load_workbook(str(path)).sheetnames
    assert "3.画面の型と共通部品" in names and "4.共通メッセージ一覧" in names
    assert DB.toc_mismatches(path) == []
