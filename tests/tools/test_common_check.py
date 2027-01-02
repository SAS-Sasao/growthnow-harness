"""アプリとして要る機能の点検と「提案」の問合せ（オーナー指摘 2026-12-20 夕「パスワードを忘れた人どうするのか記載がない。
アプリとして必要な機能が機能要件で落ちてないか横断的に確認できる仕組み。問合せ一覧などで提案ベースで出す」）。

templates/checklists/common-functions.yaml（CF）と common-screens.yaml（CS）・tools/req_model.py の common_function_gaps・
tools/common_check.py（list・propose）・spec_check の V4・問合せの種類「提案」を見る。
"""
import re

import pytest
import yaml

import common_check as CC
import inquiries
import req_model as RM
import spec_check
import test_spec_check as T

SCREENS = [{"id": "SC-01", "name": "ログイン", "type": "ログイン・認証", "users": ["SH-01"]},
           {"id": "SC-02", "name": "メニュー", "type": "メニュー", "users": ["SH-01"]},
           {"id": "SC-03", "name": "受注の登録", "type": "登録・更新", "functions": ["FN-001"], "bp": ["BP-01"], "users": ["SH-01"]},
           {"id": "SC-04", "name": "受注の検索と一覧", "type": "検索と一覧", "functions": ["FN-001"], "bp": ["BP-01"], "users": ["SH-01"]}]
FNS = [{"id": "FN-001", "name": "受注の登録", "kind": "機能", "br": ["BR-001"]},
       {"id": "FN-002", "name": "請求書の発行", "kind": "帳票", "br": ["BR-001"], "rules": ["請求書の再発行は新しい番号で出す"]}]


def _fr(**kw):
    return {"items": [dict(x) for x in FNS], "screens": [dict(s) for s in SCREENS]} | kw


def _ids(gs):
    return {g["id"] for g in gs}


def test_点検表の形_どの項目にも条件と言葉と問いと案がある():
    cf = RM.load_common_functions()
    cs = RM.load_common_screens()
    assert len(cf) >= 15 and len({c["id"] for c in cf}) == len(cf)
    for c in cf:
        assert re.fullmatch(r"CF-\d{2}", c["id"]) and c.get("when") and c.get("side") in ("機能", "非機能", "両方"), c["id"]
        re.compile(c["match"])
        for k in ("name", "area", "why", "gap", "ask", "proposal"):
            assert str(c.get(k) or "").strip(), (c["id"], k)
        assert "？" in c["ask"] and "代案" in c["ask"] and "…" not in c["ask"] + c["proposal"], c["id"]
        assert set(c["when"]) <= {"screen_types", "fn_kinds", "words", "min_screens"}, c["id"]
        for t in c["when"].get("screen_types") or []:
            assert t in RM.SCREEN_TYPES, (c["id"], t)
    for c in cs:   # 共通の画面の点検表にも、提案にするための文がある
        assert c.get("gap") and "？" in str(c.get("ask")) and c.get("proposal"), c["id"]
    names = {c["name"] for c in cf}
    for want in ("パスワードを忘れたときの再設定", "パスワードの変更", "連続して失敗したときのロックと解除", "ログアウト", "多要素認証の要否",
                 "利用者の停止（退職・異動・取引の終わり）", "一覧の出力（CSV・Excel）", "取り込めなかったデータの扱い", "エラーのときの画面"):
        assert want in names, want
    lists = yaml.safe_load((RM.HERE / "tests/tools/fixtures/lists.yaml").read_text(encoding="utf-8"))
    assert "提案" in lists["lists"]["inquiry_kind"]["values"]


def test_ログインがあればパスワードの再設定などが抜けとして出て_書けば消える():
    gs = RM.common_function_gaps(_fr())
    ids = _ids(gs)
    for want in ("CF-01", "CF-02", "CF-04", "CF-06", "CF-07", "CF-12", "CF-15", "CF-16", "CF-17"):
        assert want in ids, want
    g = next(x for x in gs if x["id"] == "CF-01")
    assert "ログイン・認証の画面がある（ログイン）" in g["reason"] and g["basis"] == ["SC-01"] and g["stage"] == "要件"
    assert "SC-01" not in g["reason"]                                    # 理由の文に ID を並べない（ID は basis）
    assert "CF-14" not in ids                                            # 帳票の再発行は書いてある
    # 帳票の「再発行」ではパスワードの再設定にならない（言葉の当たり方）
    fr = _fr()
    fr["items"][0]["exceptions"] = ["パスワードを忘れたときは本人がメールのリンクから設定し直す"]
    fr["items"].append({"id": "FN-003", "name": "ログアウト", "kind": "機能"})
    ids = _ids(RM.common_function_gaps(fr))
    assert "CF-01" not in ids and "CF-06" not in ids
    # 書き方が違っても common で満たせる
    fr["items"].append({"id": "FN-004", "name": "自分の合言葉を入れ替える", "kind": "機能", "common": ["CF-02"]})
    assert "CF-02" not in _ids(RM.common_function_gaps(fr))
    # 要らないものは除外に理由を書けば点検しない（理由が無ければ点検する）
    fr["functions_excluded"] = [{"id": "CF-17", "reason": "手引きは発注元が配る"}, {"id": "CF-12"}]
    ids = _ids(RM.common_function_gaps(fr))
    assert "CF-17" not in ids and "CF-12" in ids
    # ログインが無ければ認証の項目は当てはまらない
    nolog = _fr(screens=[s for s in SCREENS if s["type"] != "ログイン・認証"])
    assert not {"CF-01", "CF-02", "CF-07"} & _ids(RM.common_function_gaps(nolog))


def test_非機能の項目は非機能要件とインフラ方針の文で見る():
    nf = {"items": [{"id": "NF-01", "category": "セキュリティ", "requirement": "ログインの方式",
                     "target": "社外の人は多要素認証を使う。操作が無いまま 30 分でログアウトする"}]}
    ids = _ids(RM.common_function_gaps(_fr(), nf))
    assert "CF-07" not in ids and "CF-05" not in ids
    fr = _fr()
    fr["items"][0]["rules"] = ["多要素認証を使う"]                       # 機能要件にだけ書いても非機能の項目は満たさない
    assert "CF-07" in _ids(RM.common_function_gaps(fr))
    infra = {"items": [{"id": "IP-01", "policy": "パスワードは 15 文字以上。よく使われるものは登録させない"}]}
    assert "CF-08" not in _ids(RM.common_function_gaps(_fr(), None, [infra]))


def test_パスワードの再設定を決めたのに画面が無いと共通の画面_CS_10():
    fr = _fr()
    fr["items"][0]["exceptions"] = ["パスワードを忘れたときは本人が画面から設定し直す"]
    assert "CS-10" in _ids(RM.common_screen_gaps(fr))
    fr["screens"].append({"id": "SC-05", "name": "パスワードの再設定", "type": "ログイン・認証"})
    assert "CS-10" not in _ids(RM.common_screen_gaps(fr))


def _root(tmp_path, fr=None, nf=None):
    files = dict(T.OK_REQ)
    files[T.R("functional-requirements.yaml")] = yaml.safe_dump(fr or _fr(), allow_unicode=True, sort_keys=False)
    if nf is not None:
        files[T.R("nonfunctional-requirements.yaml")] = yaml.safe_dump(nf, allow_unicode=True, sort_keys=False)
    files[T.R("inquiries.yaml")] = "meta: {title: 問合せ一覧}\nitems:\n  - {id: INQ-001, kind: 抜け, question: 既存の問い？, status: 回答済}\n"
    return T.make(tmp_path, files)


def test_propose_は抜けごとに提案の候補を書き_merge_の後も二重に出さず_除外したものは出さない(tmp_path, capsys):
    root = _root(tmp_path)
    assert CC.cmd_propose(root, dry=True) == 0
    cand = root / "docs/01-requirements" / CC.CAND_FILE
    assert not cand.exists()                                            # dry-run は書かない
    assert CC.cmd_propose(root, dry=False) == 0
    rows = yaml.safe_load(cand.read_text(encoding="utf-8"))["items"]
    by = {r["from_check"][0]: r for r in rows}
    r = by["CF-01"]
    assert r["id"].startswith("C-CC-") and r["kind"] == "提案" and r["stage"] == "要件" and r["due"] == "TBD"
    assert r["question"].startswith("パスワードを忘れた人がログインし直す手段がありません。") and "代案:" in r["question"]
    assert r["proposal"] and r["alternatives"] and "ログイン" in r["reason"] and r["blocks"] == ["SC-01"]
    assert all(inquiries.CAND_RE.fullmatch(x["id"]) for x in rows)       # リードの merge が読む形
    n = len(rows)
    assert CC.cmd_propose(root, dry=False) == 0                          # 2 回目: 候補にあるものは出さない
    assert len(yaml.safe_load(cand.read_text(encoding="utf-8"))["items"]) == n
    assert inquiries.merge(root, dry=False) == 0                         # リードが番号を振る
    assert not cand.exists()
    inq = yaml.safe_load((root / T.R("inquiries.yaml")).read_text(encoding="utf-8"))["items"]
    props = [x for x in inq if x.get("kind") == "提案"]
    assert len(props) == n and props[0]["id"] == "INQ-002" and props[0]["status"] == "下書き" and props[0]["from_check"]
    capsys.readouterr()
    assert CC.cmd_propose(root, dry=False) == 0 and not cand.exists()    # 3 回目: 問合せ一覧にあるものは出さない
    assert "0 件" in capsys.readouterr().out
    # 回答の後: CF-01 は採用して機能要件に足し、CF-17 は不採用で除外に理由と問合せを書く
    i17 = next(x["id"] for x in props if x["from_check"] == ["CF-17"])
    fr = _fr(functions_excluded=[{"id": "CF-17", "reason": "手引きは発注元が配る", "inquiry": [i17]}])
    fr["items"].append({"id": "FN-003", "name": "パスワードの再設定", "kind": "機能", "description": "本人がパスワードを忘れたときに設定し直す"})
    (root / T.R("functional-requirements.yaml")).write_text(yaml.safe_dump(fr, allow_unicode=True, sort_keys=False), encoding="utf-8")
    left = {g["id"]: g for g in CC.gaps(CC.load(root))}
    assert "CF-01" not in left and "CF-17" not in left and left["CF-02"]["proposed"]
    # 新しく当てはまる項目だけが次の提案になる: 帳票の再発行の決まりを外すと CF-14、再設定を機能に足したので再設定の画面（CS-10）
    fr["items"][1]["rules"] = ["帳票は画面で見るだけ"]
    (root / T.R("functional-requirements.yaml")).write_text(yaml.safe_dump(fr, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert CC.cmd_propose(root, dry=False) == 0
    assert sorted(r["from_check"][0] for r in yaml.safe_load(cand.read_text(encoding="utf-8"))["items"]) == ["CF-14", "CS-10"]


def test_spec_check_の_V4_は抜けと提案の状態を出し_除外の理由が無いと警告(tmp_path):
    root = _root(tmp_path, _fr(functions_excluded=[{"id": "CF-06"}, {"id": "CF-99", "reason": "要らない"}]))
    rep = spec_check.run(root, None, False)
    v4 = [i["msg"] for i in rep.items if i["code"] == "V4"]
    assert all(i["level"] == "warn" for i in rep.items if i["code"] == "V4")
    cf01 = next(m for m in v4 if "CF-01" in m)
    assert "パスワードを忘れたときの再設定" in cf01 and "common_check.py propose" in cf01
    assert any("CF-06" in m and "理由" in m for m in v4) and any("CF-99" in m and "点検表" in m for m in v4)
    CC.cmd_propose(root, dry=False)
    rep = spec_check.run(root, None, False)
    cf01 = next(i["msg"] for i in rep.items if i["code"] == "V4" and "CF-01" in i["msg"])
    assert "C-CC-" in cf01 and "回答を待っている" in cf01
    assert "L1" not in {i["code"] for i in rep.items}                   # 種類「提案」は選択肢にある


def test_問合せ一覧の_Excel_は提案があるときだけ代案と理由の列を出す(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl
    import render
    base = {"items": [{"id": "INQ-001", "kind": "抜け", "question": "既存の問い？", "status": "回答済"}]}
    render.inquiries_xlsx(base, tmp_path / "a.xlsx")
    head = [c.value for c in openpyxl.load_workbook(tmp_path / "a.xlsx")["問合せ一覧"][1]]
    assert "代案" not in head and "当てはまった理由" not in head
    base["items"].append({"id": "INQ-002", "kind": "提案", "question": "パスワードを変える手段がありません。案でよいですか？",
                          "proposal": "変える画面", "alternatives": ["管理者に頼む", "社内の認証の仕組みで変える"],
                          "reason": "ログインの画面がある", "from_check": ["CF-02"], "status": "下書き"})
    render.inquiries_xlsx(base, tmp_path / "b.xlsx")
    ws = openpyxl.load_workbook(tmp_path / "b.xlsx")["問合せ一覧"]
    head = [c.value for c in ws[1]]
    assert head[2:6] == ["問い", "推す案", "代案", "当てはまった理由"]
    assert "管理者に頼む" in str(ws.cell(row=3, column=5).value) and ws.cell(row=3, column=6).value == "ログインの画面がある"
