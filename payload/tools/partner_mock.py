#!/usr/bin/env python3
"""partner_mock — 外部結合の相手の模擬を、外部 IF の原本（interfaces.yaml。外部 IF 一覧 DOC-D15・IF 詳細設計書 DOC-D25）から作る。

オーナー（2026-12-25）「今回のお試し案件は外部システムと接続は出来ないからシナリオ作るまでになる気がする ※moc作ってテストしてもいいけど」。
相手の検証環境がまだ無い時期（実案件でも相手の準備が遅れる時期）に、外部結合のシナリオを模擬の相手で回すための物を作る。
模擬で通っても本物の相手で確かめたことにはならない。回した相手は外部結合テストの原本のパターンの `ran` に残し、
`tools/level_cover.py --counts` が「模擬で済んだ / 本物でまだ」を出す。方法の台帳は MT-TS-16。

  uv run python tools/partner_mock.py plan             # IF ごとの模擬の種類と、観点ごとに起こすこと（書かない）
  uv run python tools/partner_mock.py write            # tests/external/mocks/ に書く（compose.yaml・WireMock の対応・見本のファイル）
  docker compose -f tests/external/mocks/compose.yaml up -d
  EXTERNAL_IF_MODE=mock uv run pytest tests/external    # 模擬の相手で外部結合のテストを回す

模擬の種類（外部 IF の方式から決める）:
  sftp      ファイルで受け渡す IF（CSV・固定長・EDI・SFTP など）。atmoz/sftp の置き場に、受ける IF は見本のファイル
            （正常・形の誤り・文字コードの崩れ・0 件・上限を超える件数・二重）を置き、送る IF は置き場を空けて待つ
  wiremock  こちらから呼ぶ API。WireMock の対応（正常・形の誤り・接続断・時間切れ・決めた回数だけ失敗してから通る）
  caller    相手から呼ばれる API。相手の代わりに送る要求の見本（正常・形の誤り・二重）を置く
遅延と切断は、IF ごとの口に Toxiproxy を挟んで起こす（toxiproxy.json。latency・timeout・reset_peer）。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import level_cover as LC  # noqa: E402

OUT = "tests/external/mocks"
# 像は版の名前と digest で固定する（同じ物で何度でも回せるように）。digest と更新の時期は 2026-12-25 に Docker Hub・ghcr.io・GitHub で確かめた
IMAGES = {
    "wiremock": "wiremock/wiremock:3.13.3@sha256:69813a9bda7dc3b9761d009a93bc7ea1cd716d148eb0616572faba9b6cc079a3",
    "sftp": "atmoz/sftp@sha256:cf3fbb95fb4577657af5962164a3dc020df68d56ad416014f5b9fafdec62dbb3",
    "toxiproxy": "ghcr.io/shopify/toxiproxy:2.13.0@sha256:5d3dae09bc185dcc5ff6cf43abf6062a4a720aff0c4306a471e773acdcd107aa",
}
# 道具ごとのライセンスと最後の更新（更新が止まった物は既定にしない。1 年を超えて止まっていれば代わりを比べ直す）
TOOLS = {
    "wiremock": {"license": "Apache-2.0", "last_update": "2026-12-15（3.13.3 の公開）。リポジトリの最後の commit 2026-12-23", "checked": "2026-12-25"},
    "sftp": {"license": "MIT", "last_update": "2026-12-09（Debian trixie に上げた）。その前は 2024-09-14 で、2 年あまり止まっていた", "checked": "2026-12-25"},
    "toxiproxy": {"license": "MIT", "last_update": "2026-10-14（2.13.0 の公開）。リポジトリの最後の commit 2026-12-17", "checked": "2026-12-25"},
}
SFTP_USER = "partner"
PORT_BASE = 20001
TIMEOUT_MS = 60000   # 時間切れの見本（こちらの待ちの上限より長くする。待ちの上限は案件の方式設計で決める）
OVER_LIMIT = 10001   # 件数の上限が IF に書かれていないときの、上限を超える件数の見本

CANNOT = [
    ("相手の実際の振る舞い（項目の解釈・コードの置き換え・業務の判断）", "模擬は IF の設計から作るので、設計の誤りや相手の仕様書との食い違いは模擬でも同じに誤る。本物の相手で確かめる"),
    ("相手の性能（応答の時間・処理できる件数・混む時間帯）", "模擬の遅延は決めた値を返すだけ。性能は本物の相手か、相手が出す値で確かめる"),
    ("認証と鍵の運用（鍵の発行・期限・入れ替え・IP の許可）", "模擬は固定の鍵とパスワードで通す。運用は本物の相手と手順を合わせて確かめる"),
    ("相手の環境の設定（置き場の権限・ファイルの消し方・文字コードの設定）", "模擬の置き場は手元の Docker。本物の置き場の設定は相手とつなぐ日に確かめる"),
    ("相手の止まり方と戻り方（計画の停止・障害の後の再開）", "模擬は止めて戻すだけ。相手の停止の連絡と再開の手順は運用の取り決めで確かめる"),
]
CAN = [
    ("こちらの作りの正常の流れ（作る・置く・取る・取り込む）", "形の決まった見本で、毎回同じに回せる"),
    ("形の誤り・文字コードの崩れ・0 件・上限を超える件数・二重の扱い", "本物の相手では作りにくい誤りの見本を、何度でも置ける"),
    ("相手の異常（つながらない・切れる・時間切れ・置けない）と再送", "Toxiproxy と WireMock で決めた回数・時間だけ起こせる"),
]


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    return [] if v is None else list(v) if isinstance(v, (list, tuple)) else [v]


def kind_of(itf: dict) -> str:
    text = _s(itf.get("method")) + " " + _s(itf.get("format"))
    if LC.FILE_LIKE.search(text):
        return "sftp"
    return "caller" if "受" in _s(itf.get("direction")) else "wiremock"


def encoding_of(itf: dict) -> tuple[str, bool]:
    """(Python の文字コードの名前, 原本で決まっているか)。決まっていなければ仮に UTF-8 で作る。"""
    text = " ".join(_s(itf.get(k)) for k in ("method", "format", "note"))
    if re.search(r"Shift[_ -]?JIS|SJIS|CP932|MS932", text, re.I):
        return "shift_jis", True
    if re.search(r"EUC", text, re.I):
        return "euc_jp", True
    return "utf-8", bool(re.search(r"UTF-?8", text, re.I))


def _fields(itf: dict) -> list[dict]:
    out = []
    for f in _list(itf.get("fields")):
        out.append(f if isinstance(f, dict) else {"name": _s(f)})
    return [f for f in out if _s(f.get("name"))] or [{"name": "ID"}, {"name": "VALUE"}]


def _value(f: dict, n: int) -> str:
    t = _s(f.get("type")).lower()
    if t.startswith(("int", "num", "dec")):
        return str(n)
    m = re.search(r"\((\d+)\)", t)
    return f"T{n:0{max(1, min(int(m.group(1)) - 1, 6)) if m else 4}d}"


def _limit(itf: dict) -> int:
    """上限を超える件数の見本の行の数。原本に上限・最大が書かれていればその 1 つ上（平均や見込みの件数は上限と読まない）。"""
    m = re.search(r"(?:上限|最大|まで)\D{0,6}?([\d,]+)\s*(件|行)", " ".join(_s(itf.get(k)) for k in ("format", "frequency", "note")))
    return int(m.group(1).replace(",", "")) + 1 if m else OVER_LIMIT


def plan(items: list[dict]) -> list[dict]:
    """[{id, name, mock, direction, encoding, cases: [{aspect, name, how}]}]。観点は level_cover.needs_of と同じ導き方。"""
    out = []
    for i, itf in enumerate([x for x in items if isinstance(x, dict) and _s(x.get("id")) and _s(x.get("status")) != "削除"]):
        iid, mock, port = _s(itf["id"]), kind_of(itf), PORT_BASE + i
        enc, decided = encoding_of(itf)
        recv = "受" in _s(itf.get("direction"))
        cases = []
        for a in LC.needs_of(itf):
            if mock == "sftp" and recv:
                how = {"正常": "置き場に normal.csv を置き、こちらが取って取り込む",
                       "形式": "項目の数が違う wrong-format.csv を置く",
                       "文字コード": f"決めた文字コード（{enc}）で読めない broken-encoding.csv を置く",
                       "件数": "見出しだけの empty.csv と、上限を超える many.csv を置く",
                       "二重": "同じ名前・同じ中身の duplicate-1.csv と duplicate-2.csv を続けて置く",
                       "相手の異常": f"Toxiproxy の {iid} に reset_peer を足して、取る途中で切る",
                       "再送": f"Toxiproxy の {iid} に timeout を足し、決めた回数の後に外す"}.get(a)
            elif mock == "sftp":
                how = {"正常": f"置き場の {iid} にこちらが置き、置かれたファイルを取り出して確かめる",
                       "形式": "置かれたファイルの項目の数と並びを、相手の連携の仕様書の写しと比べる",
                       "文字コード": f"置かれたファイルが決めた文字コード（{enc}）で読め、外字を置き換えたかを確かめる",
                       "件数": "0 件の回と最大の件数の回に、置かれたファイルの行の数を確かめる",
                       "相手の異常": f"置き場の {iid} を読み取りだけにする（置けない）か、Toxiproxy の {iid} に reset_peer を足す",
                       "再送": f"Toxiproxy の {iid} に timeout を足し、決めた回数の後に外して、送り直しが 1 回だけ届くかを確かめる"}.get(a)
            elif mock == "wiremock":
                how = {"正常": "要求の頭 X-Mock-Case が無ければ 200 を返す",
                       "形式": "X-Mock-Case: format で 400 を返す",
                       "相手の異常": "X-Mock-Case: reset で接続を切り、X-Mock-Case: timeout で時間切れまで待たせる",
                       "再送": "X-Mock-Case: retry で、決めた回数だけ 503 を返した後に 200 を返す",
                       "文字コード": "応答の本文に外字を入れた X-Mock-Case: charset を返す",
                       "件数": "X-Mock-Case: many で上限の件数の応答を返す"}.get(a)
            else:
                how = {"正常": "相手の代わりに request-normal.json を送る",
                       "形式": "相手の代わりに request-wrong-format.json を送る",
                       "二重": "同じ request-normal.json を 2 度送る",
                       "相手の異常": "相手の代わりに途中で切る（Toxiproxy の reset_peer）",
                       "再送": "同じ要求を決めた間隔で送り直す",
                       "文字コード": "外字を入れた request-charset.json を送る",
                       "件数": "上限の件数の request-many.json を送る"}.get(a)
            cases.append({"aspect": a, "name": f"{iid} {a}", "how": how or "（起こし方を決めて README に足す）"})
        out.append({"id": iid, "name": _s(itf.get("name")), "mock": mock, "direction": _s(itf.get("direction")),
                    "encoding": enc, "encoding_decided": decided, "port": port, "cases": cases, "itf": itf})
    return out


# ---------------------------------------------------------------- 書き出し
def _csv(rows: list[list[str]], enc: str) -> bytes:
    return ("\r\n".join(",".join(r) for r in rows) + "\r\n").encode(enc)


def _sftp_files(d: pathlib.Path, p: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    fs, enc = _fields(p["itf"]), p["encoding"]
    head = [_s(f["name"]) for f in fs]
    rows = [[_value(f, n) for f in fs] for n in range(1, 4)]
    if "受" not in p["direction"]:
        (d / ".keep").write_text("", encoding="utf-8")
        return
    (d / "normal.csv").write_bytes(_csv([head, *rows], enc))
    (d / "wrong-format.csv").write_bytes(_csv([head, rows[0] + ["EXTRA"], rows[1][:-1] or ["X"]], enc))
    bad = b"\xff\xfe\xfd" if enc == "utf-8" else b"\x82\xff\x82\xff"
    (d / "broken-encoding.csv").write_bytes(_csv([head], enc) + bad + b"\r\n")
    (d / "empty.csv").write_bytes(_csv([head], enc))
    (d / "many.csv").write_bytes(_csv([head, *[[_value(f, n) for f in fs] for n in range(1, _limit(p["itf"]) + 1)]], enc))
    (d / "duplicate-1.csv").write_bytes(_csv([head, *rows], enc))
    (d / "duplicate-2.csv").write_bytes(_csv([head, *rows], enc))


def _body(p: dict) -> dict:
    return {_s(f["name"]): _value(f, 1) for f in _fields(p["itf"])}


def _wiremock(d: pathlib.Path, p: dict) -> None:
    m = d / "wiremock/mappings"
    m.mkdir(parents=True, exist_ok=True)
    iid, path = p["id"], _s(p["itf"].get("path")) or f"/{p['id']}"
    method = "POST" if "送" in p["direction"] else "ANY"

    def req(case: str | None) -> dict:
        r = {"method": method, "urlPath": path}
        if case:
            r["headers"] = {"X-Mock-Case": {"equalTo": case}}
        return r

    maps = {
        "normal": {"priority": 10, "request": req(None), "response": {"status": 200, "jsonBody": _body(p)}},
        "format": {"priority": 1, "request": req("format"), "response": {"status": 400, "jsonBody": {"error": "形が違う（模擬）"}}},
        "reset": {"priority": 1, "request": req("reset"), "response": {"fault": "CONNECTION_RESET_BY_PEER"}},
        "timeout": {"priority": 1, "request": req("timeout"), "response": {"status": 200, "fixedDelayMilliseconds": TIMEOUT_MS}},
        "charset": {"priority": 1, "request": req("charset"),
                    "response": {"status": 200, "jsonBody": {k: "髙﨑①" for k in _body(p)}}},
    }
    times = int(re.sub(r"\D", "", _s((p["itf"].get("retry") or {}).get("times")) or "0") or 0) if isinstance(p["itf"].get("retry"), dict) else 0
    state = "Started"
    for k in range(1, times + 1):
        maps[f"retry-{k}"] = {"priority": 1, "scenarioName": f"{iid}-retry", "requiredScenarioState": state,
                              "newScenarioState": f"failed-{k}", "request": req("retry"), "response": {"status": 503}}
        state = f"failed-{k}"
    if times:
        maps[f"retry-{times + 1}"] = {"priority": 1, "scenarioName": f"{iid}-retry", "requiredScenarioState": state,
                                      "request": req("retry"), "response": {"status": 200, "jsonBody": _body(p)}}
    for name, body in maps.items():
        (m / f"{iid}-{name}.json").write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _caller(d: pathlib.Path, p: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    body = _body(p)
    (d / "request-normal.json").write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (d / "request-wrong-format.json").write_text(json.dumps({"unknown": "x"}, ensure_ascii=False) + "\n", encoding="utf-8")
    (d / "request-charset.json").write_text(json.dumps({k: "髙﨑①" for k in body}, ensure_ascii=False) + "\n", encoding="utf-8")


def _readme(plans: list[dict]) -> str:
    lines = ["# 外部結合の相手の模擬", "",
             "`tools/partner_mock.py write` が外部 IF の原本（interfaces.yaml）から作った。手で直さず、原本を直して作り直す。", "",
             "```bash", "docker compose -f tests/external/mocks/compose.yaml up -d",
             "EXTERNAL_IF_MODE=mock uv run pytest tests/external   # 模擬の相手で回す", "```", "",
             "回した結果は、外部結合テストの原本（external-tests.yaml）のパターンの `ran` に `{with: 模擬, on: 日付, result: 合格}` で残す。"
             "模擬で通っても本物の相手で確かめたことにはならない。本物の相手でまだのパターンは `tools/level_cover.py --counts` に出る。", "",
             "## 模擬で確かめられること", "", "| 確かめられること | 理由 |", "|---|---|", *[f"| {a} | {b} |" for a, b in CAN], "",
             "## 模擬では確かめられないこと（本物の相手で確かめる）", "", "| 確かめられないこと | どう確かめるか |", "|---|---|",
             *[f"| {a} | {b} |" for a, b in CANNOT], "", "## IF ごとの模擬", ""]
    for p in plans:
        enc = p["encoding"] if p["encoding_decided"] else f"{p['encoding']}（仮。文字コードが原本で決まっていない。決まったら原本を直して作り直す）"
        lines += [f"### {p['id']} {p['name']}（{p['mock']}・{p['direction']}・{enc}・Toxiproxy の口 {p['port']}）", "",
                  "| 観点 | 起こし方 |", "|---|---|", *[f"| {c['aspect']} | {c['how']} |" for c in p["cases"]], ""]
    return "\n".join(lines)


def write(out: pathlib.Path, items: list[dict]) -> list[str]:
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    plans = plan(items)
    for p in plans:
        if p["mock"] == "sftp":
            _sftp_files(out / p["id"], p)
        elif p["mock"] == "wiremock":
            _wiremock(out, p)
        else:
            _caller(out / p["id"], p)
    sftp = [p for p in plans if p["mock"] == "sftp"]
    services = {
        "wiremock": {"image": IMAGES["wiremock"], "volumes": ["./wiremock:/home/wiremock"], "ports": ["8080:8080"]},
        "sftp": {"image": IMAGES["sftp"], "command": f"{SFTP_USER}:{SFTP_USER}:1001:1001",
                 "volumes": [f"./{p['id']}:/home/{SFTP_USER}/{p['id']}" for p in sftp], "ports": ["2222:22"]},
        "toxiproxy": {"image": IMAGES["toxiproxy"], "command": ["-host=0.0.0.0", "-config=/config/toxiproxy.json"],
                      "volumes": ["./toxiproxy.json:/config/toxiproxy.json:ro"],
                      "ports": ["8474:8474", *[f"{p['port']}:{p['port']}" for p in plans if p["mock"] != "caller"]]},
    }
    (out / "wiremock/mappings").mkdir(parents=True, exist_ok=True)
    (out / "compose.yaml").write_text("# tools/partner_mock.py が作った（手で直さない）\n" +
                                      yaml.safe_dump({"services": services}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tox = [{"name": p["id"], "listen": f"0.0.0.0:{p['port']}", "upstream": "sftp:22" if p["mock"] == "sftp" else "wiremock:8080",
            "enabled": True} for p in plans if p["mock"] != "caller"]
    (out / "toxiproxy.json").write_text(json.dumps(tox, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "README.md").write_text(_readme(plans) + "\n", encoding="utf-8")
    return [p["id"] for p in plans]


def main(argv=None) -> int:
    import spec_check as SC
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("cmd", choices=["plan", "write"])
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    repo = SC.Repo(root, SC.Report())
    items = (repo.d("interfaces.yaml") or {}).get("items") or []
    if a.cmd == "plan":
        for p in plan(items):
            print(f"{p['id']} {p['name']}: {p['mock']}（{p['direction']}・{p['encoding']}{'' if p['encoding_decided'] else '（仮）'}）")
            for c in p["cases"]:
                print(f"  - {c['aspect']}: {c['how']}")
        return 0
    got = write(root / OUT, items)
    print(f"partner_mock: {len(got)} 本の外部 IF の模擬を {OUT}/ に書いた")
    return 0


if __name__ == "__main__":
    sys.exit(main())
