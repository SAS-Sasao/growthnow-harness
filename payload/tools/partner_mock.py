#!/usr/bin/env python3
"""partner_mock — 外部結合の相手の模擬を、外部 IF の原本（interfaces.yaml。外部 IF 一覧 DOC-D15・IF 詳細設計書 DOC-D25）から作る。

相手の検証環境がまだ無い時期に、外部結合のシナリオを模擬の相手で回すための物を作る。
模擬で通っても本物の相手で確かめたことにはならない。回した相手は外部結合テストの原本のパターンの `ran` に残し、
`tools/level_cover.py --counts` が、本物でまだ（未実施）の数と、そのうち模擬で合格した数を出す。方法の台帳は MT-TS-16。

原本に書いていない値（文字コード・件数の上限・パスなど）は、模擬を動かすために仮の値を置き、「仮」として数と一緒に出す（plan・write・README）。
書いてあるかは、1 つに決まる書き方だけを決まっていると読む（候補が 2 つ・未定・仮と書いた物は決まっていない）。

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
import csv
import io
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import level_cover as LC  # noqa: E402
import source_yaml as yaml  # noqa: E402

OUT = "tests/external/mocks"
# 像は版の名前と digest で固定する（同じ物で何度でも回せるように）。digest が今も取れることと更新の時期は、2027-01-02 に registry の API と GitHub で確かめた（像は取っていない）
IMAGES = {
    "wiremock": "wiremock/wiremock:3.13.3@sha256:69813a9bda7dc3b9761d009a93bc7ea1cd716d148eb0616572faba9b6cc079a3",
    "sftp": "atmoz/sftp@sha256:cf3fbb95fb4577657af5962164a3dc020df68d56ad416014f5b9fafdec62dbb3",
    "toxiproxy": "ghcr.io/shopify/toxiproxy:2.13.0@sha256:5d3dae09bc185dcc5ff6cf43abf6062a4a720aff0c4306a471e773acdcd107aa",
}
# 道具ごとのライセンスと最後の更新（更新が止まった物は既定にしない。1 年を超えて止まっていれば代わりを比べ直す）
TOOLS = {
    "wiremock": {"license": "Apache-2.0", "last_update": "2026-12-15（3.13.3 の公開）。リポジトリの最後の push 2026-12-28", "checked": "2027-01-02"},
    "sftp": {"license": "MIT", "last_update": "2026-12-09（Debian trixie に上げた）。その前は 2024-09-14 で、2 年あまり止まっていた。固定した像は 2026-12-23 の版で、付いているタグが無い", "checked": "2027-01-02"},
    "toxiproxy": {"license": "MIT", "last_update": "2026-10-14（2.13.0 の公開）。リポジトリの最後の push 2026-12-29", "checked": "2027-01-02"},
}
SFTP_USER = "partner"
PORT_BASE = 20001
TIMEOUT_MS = 60000   # 時間切れの見本（こちらの待ちの上限より長くする。待ちの上限は案件の方式設計で決める）
OVER_LIMIT = 10001   # 件数の上限が IF に書かれていないときの、上限を超える件数の見本
MADE = ".made"       # 前に作ったファイルの一覧（作り直すときに、要らなくなった物だけを消す）
DIRECTIONS = ("送る", "受ける")
API_LIKE = re.compile(r"API|HTTP|REST|SOAP|GraphQL", re.I)
OPEN = re.compile(LC.UNDECIDED.pattern + r"|仮[。、（(の]|^仮|（仮）|候補|検討中", re.I)   # この語のある欄は、値が書いてあっても決まっていない
CODECS = (("shift_jis", r"Shift[_ -]?JIS|SJIS"), ("cp932", r"CP932|MS932|Windows-31J"), ("euc_jp", r"EUC"), ("utf-8", r"UTF-?8"),
          ("", r"EBCDIC|UTF-?16|ISO-?2022"))   # "" は、この道具では見本を作れない文字コード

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


def _text(itf: dict, *keys: str) -> str:
    return "。".join(_s(itf.get(k)) for k in keys if _s(itf.get(k)))


def _closed(itf: dict, *keys: str) -> str:
    """決まっていると読んでよい欄だけの文（未定・仮・候補と書いた欄を除く）。"""
    return "。".join(_s(itf.get(k)) for k in keys if _s(itf.get(k)) and not OPEN.search(_s(itf.get(k))))


def kind_of(itf: dict) -> tuple[str, bool]:
    """(模擬の種類, 原本で決まっているか)。方式（method）がファイルか API のどちらか 1 つに読めるときだけ決まっている。"""
    method, fmt = _s(itf.get("method")), _s(itf.get("format"))
    file_, api = bool(LC.FILE_LIKE.search(method)), bool(API_LIKE.search(method))
    decided = file_ != api and not OPEN.search(method)
    if file_ or (not api and LC.FILE_LIKE.search(fmt)):
        return "sftp", decided
    return ("caller" if "受" in _s(itf.get("direction")) else "wiremock"), decided


def encoding_of(itf: dict) -> tuple[str, bool]:
    """(Python の文字コードの名前, 原本で決まっているか)。決まっていなければ、書いてある物か UTF-8 を仮に使う。"""
    keys = ("method", "format", "note")
    names = [n for n, rx in CODECS if re.search(rx, _text(itf, *keys), re.I)]
    closed = [n for n, rx in CODECS if re.search(rx, _closed(itf, *keys), re.I)]
    return next((n for n in names if n), "utf-8"), len(names) == 1 and names == closed and bool(names[0])


def _fields(itf: dict) -> list[dict]:
    out = []
    for f in _list(itf.get("fields")):
        out.append(f if isinstance(f, dict) else {"name": _s(f)})
    return [f for f in out if _s(f.get("name"))] or [{"name": "ID", "type": "int"}, {"name": "VALUE", "type": "int"}]


TYPE = re.compile(r"^\s*(string|char|varchar|integer|int|number|decimal|enum)\s*(?:\((.*)\))?\s*$", re.I)


def _value(f: dict, n: int) -> str:
    """項目の型と桁に収まる見本の値（n 行目）。型が読めない項目は文字として作り、仮に数える。"""
    m = TYPE.match(_s(f.get("type")))
    base, arg = (m.group(1).lower(), _s(m.group(2))) if m else ("", "")
    if base == "enum" and arg:
        vals = [x.strip() for x in arg.split(",") if x.strip()]
        return vals[(n - 1) % len(vals)]
    nums = [int(x) for x in re.findall(r"\d+", arg)]
    if base in ("integer", "int", "number", "decimal"):
        digits = nums[0] - (nums[1] if len(nums) > 1 else 0) if nums else 9
        return str(n % 10 ** max(1, digits))
    if re.match(r"(date|timestamp)", _s(f.get("type")), re.I):
        return f"2027-04-{(n - 1) % 28 + 1:02d}"
    size = nums[0] if nums else 6
    return ("T" + f"{n:05d}"[-(size - 1):] if size > 1 else str(n % 10)) if size < 6 else f"T{n:05d}"


def _typed(f: dict) -> bool:
    m = TYPE.match(_s(f.get("type")))
    return bool(m) and (m.group(1).lower() != "enum" or bool(_s(m.group(2))))


LIMIT = re.compile(r"(?:上限|最大)[^\d。、]{0,6}([\d,]+)\s*(?:件|行)|([\d,]+)\s*(?:件|行)\s*(?:まで|以内|以下)")


def _limit(itf: dict) -> tuple[int, bool]:
    """(上限を超える件数の見本の行の数, 原本で決まっているか)。上限・最大と書かれた数が 1 つのときだけ決まっている（平均や見込みの件数は読まない）。"""
    keys = ("format", "frequency", "note")
    got = {int((a or b).replace(",", "")) for a, b in LIMIT.findall(_text(itf, *keys)) if (a or b).strip(",")}
    closed = {int((a or b).replace(",", "")) for a, b in LIMIT.findall(_closed(itf, *keys)) if (a or b).strip(",")}
    return (max(got) + 1 if got else OVER_LIMIT), len(got) == 1 and got == closed


def _times(itf: dict) -> tuple[int, bool]:
    """(失敗させる回数, 原本で決まっているか)。回数が 1 つの数で書いてあるときだけ決まっている。"""
    r = itf.get("retry")
    m = re.fullmatch(r"(\d+)\s*回?", _s(r.get("times"))) if isinstance(r, dict) else None
    return (int(m.group(1)), True) if m else (1, False)


def _form(itf: dict) -> dict:
    """受けるファイルの形: 区切り・拡張子・見出しの行・改行と、それぞれが原本で決まっているか。"""
    text, closed = _text(itf, "method", "format", "note"), _closed(itf, "method", "format", "note")
    names = {n for n, rx in (("csv", r"CSV"), ("tsv", r"TSV|タブ区切り"), ("other", r"固定長|XML|EDI|全銀|JSON|Excel")) if re.search(rx, text, re.I)}
    ext = "tsv" if names == {"tsv"} else "csv"
    no_head = bool(re.search(r"(?:見出し|ヘッダー?)(?:の?行)?(?:は|が)?\s*(?:なし|無し|無い|ない)", closed))
    head = bool(re.search(r"(?:見出し|ヘッダー?)(?:の?行)?(?:は|が)?\s*(?:あり|有り|ある|付き|つき)", closed))
    crlf, lf = "CRLF" in closed.upper(), bool(re.search(r"(?<!CR)LF", closed.upper()))
    return {"ext": ext, "delimiter": "\t" if ext == "tsv" else ",", "form_ok": len(names) == 1 and "other" not in names and bool(re.search(ext + r"|タブ", closed, re.I)),
            "head": not (no_head and not head), "head_ok": head != no_head, "eol": "\n" if lf and not crlf else "\r\n", "eol_ok": crlf != lf}


def _method(itf: dict) -> tuple[str, bool]:
    got = set(re.findall(r"\b(GET|POST|PUT|PATCH|DELETE)\b", _closed(itf, "method", "note")))
    return (got.pop(), True) if len(got) == 1 else ("ANY", False)


def assumed_of(itf: dict, needs: list[str]) -> list[dict]:
    """原本に無いので仮に置いた値。[{item, value, why}]。"""
    out: list[dict] = []

    def put(ok: bool, item: str, value: str, why: str) -> None:
        if not ok:
            out.append({"item": item, "value": value, "why": why})

    kind, kind_ok = kind_of(itf)
    label = {"sftp": "ファイルの受け渡し（SFTP）", "wiremock": "こちらから呼ぶ API", "caller": "相手から呼ばれる API"}[kind]
    put(kind_ok, "模擬の種類", label, f"方式（method）「{_s(itf.get('method')) or '空'}」が、ファイルか API のどちらか 1 つに読めない")
    put(_s(itf.get("direction")) in DIRECTIONS, "向き", "受ける" if "受" in _s(itf.get("direction")) else "送る", f"向き（direction）が {'・'.join(DIRECTIONS)} のどちらでもない")
    enc, enc_ok = encoding_of(itf)
    if kind != "sftp":
        put(enc == "utf-8", "文字コード", "utf-8", f"API の見本は JSON（UTF-8）だけを作る。原本は {enc}")
    if kind == "sftp":
        put(enc_ok, "文字コード", enc, "文字コードが原本で決まっていない（1 つに決まらないか、この道具で作れない）")
    if kind == "sftp" and "受" not in _s(itf.get("direction")):
        return out   # 送る IF は置き場を空けて待つだけで、中身を作らない
    if kind == "sftp":
        f = _form(itf)
        put(f["form_ok"], "ファイルの形", f["ext"].upper(), "形式（format）が CSV か TSV の 1 つに決まっていない（固定長・XML などの見本は作れない）")
        put(f["head_ok"], "見出しの行", "あり" if f["head"] else "なし", "見出しの行の有無が書いていない")
        put(f["eol_ok"], "改行コード", "LF" if f["eol"] == "\n" else "CRLF", "改行コードが書いていない")
    names = [x for x in _list(itf.get("fields")) if _s(x.get("name") if isinstance(x, dict) else x)]
    put(bool(names), "項目", "ID・VALUE", "項目の対応（fields）が無い")
    loose = [_s(f["name"]) for f in _fields(itf) if not _typed(f)] if names else []
    put(not loose, "項目の型", "・".join(loose) + " を文字か YYYY-MM-DD の日付で作る", "型・桁（type）が無いか、値の並べ方が決まらない")
    if "件数" in needs:
        n, ok = _limit(itf)
        put(ok, "件数の上限", f"{n - 1:,} 件", "上限・最大と書いた件数が 1 つに決まっていない")
    if kind != "sftp":
        put("JSON" in _closed(itf, "method", "format", "note").upper(), "本文の形", "JSON", "要求と応答の形が書いていない")
    if kind == "wiremock":
        put(bool(_s(itf.get("path"))), "パス", f"/{_s(itf.get('id'))}", "API のパス（path）が無い")
        put(_method(itf)[1], "メソッド", "どれでも受ける", "GET・POST などが方式（method）に書いていない")
        put(False, "エラーの番号", "形の誤り 400・失敗 503", "相手が返す番号は原本の項目に無い。相手の仕様書と照らす")
        put(False, "時間切れの長さ", f"{TIMEOUT_MS // 1000} 秒", "こちらが待つ上限は原本の項目に無い。方式設計の上限より長いかを確かめる")
        if "再送" in needs:
            k, ok = _times(itf)
            put(ok, "再送の回数", f"{k} 回失敗した後に通る", "再送の回数（retry.times）が 1 つの数でない")
    return out


def plan(items: list[dict]) -> list[dict]:
    """[{id, name, mock, direction, encoding, assumed: [{item, value, why}], cases: [{aspect, name, how}]}]。観点は level_cover.needs_of と同じ導き方。"""
    out = []
    for i, itf in enumerate([x for x in items if isinstance(x, dict) and _s(x.get("id")) and _s(x.get("status")) != "削除"]):
        iid, mock, port = _s(itf["id"]), kind_of(itf)[0], PORT_BASE + i
        enc, decided = encoding_of(itf)
        if mock != "sftp":   # API の見本は JSON で、JSON は UTF-8（RFC 8259 の 8.1）
            enc, decided = "utf-8", enc == "utf-8"
        recv = "受" in _s(itf.get("direction"))
        cases, needs, x = [], LC.needs_of(itf), _form(itf)["ext"]
        for a in needs:
            if mock == "sftp" and recv:
                how = {"正常": f"置き場に normal.{x} を置き、こちらが取って取り込む",
                       "形式": f"項目の数が違う wrong-format.{x} を置く",
                       "文字コード": f"決めた文字コード（{enc}）で読めない broken-encoding.{x} を置く",
                       "件数": f"見出しだけの empty.{x} と、上限を超える many.{x} を置く",
                       "二重": f"同じ中身の duplicate-1.{x} と duplicate-2.{x} を続けて置く。同じ名前の 2 度目は normal.{x} を置き直す",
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
                       "相手の異常": "相手の代わりに要求を送り、応答を待たずに接続を切る",
                       "再送": "同じ要求を決めた間隔で送り直す",
                       "文字コード": "外字を入れた request-charset.json を送る",
                       "件数": "上限の件数の request-many.json を送る"}.get(a)
            cases.append({"aspect": a, "name": f"{iid} {a}", "how": how or "（起こし方を決めて README に足す）"})
        out.append({"id": iid, "name": _s(itf.get("name")), "mock": mock, "direction": _s(itf.get("direction")),
                    "encoding": enc, "encoding_decided": decided, "port": port, "cases": cases, "itf": itf, "needs": needs, "assumed": assumed_of(itf, needs)})
    return out


# ---------------------------------------------------------------- 書き出し
def _rows(p: dict, n: int) -> list[list[str]]:
    fs = _fields(p["itf"])
    return [[_value(f, k) for f in fs] for k in range(1, n + 1)]


def _table(p: dict, rows: list[list[str]]) -> bytes:
    f, buf = _form(p["itf"]), io.StringIO()
    head = [[_s(x["name"]) for x in _fields(p["itf"])]] if f["head"] else []
    csv.writer(buf, delimiter=f["delimiter"], lineterminator=f["eol"]).writerows(head + rows)
    try:
        return buf.getvalue().encode(p["encoding"])
    except UnicodeEncodeError as e:
        raise SystemExit(f"partner_mock: {p['id']} の項目の名前か値「{e.object[e.start:e.end]}」は、決めた文字コード（{p['encoding']}）で書けない。原本を直す")


def _sftp_files(d: pathlib.Path, p: dict) -> dict[pathlib.Path, bytes]:
    if "受" not in p["direction"]:
        return {d / ".keep": b""}
    f, rows = _form(p["itf"]), _rows(p, 3)
    eol = f["eol"].encode()
    bad = b"\xff\xfe\xfd" if p["encoding"] == "utf-8" else b"\x82\xff\x82\xff"
    files = {"normal": _table(p, rows), "wrong-format": _table(p, [rows[0] + ["EXTRA"], rows[1][:-1] or ["X"]]),
             "broken-encoding": _table(p, []) + bad + eol, "empty": _table(p, []), "many": _table(p, _rows(p, _limit(p["itf"])[0])),
             "duplicate-1": _table(p, rows), "duplicate-2": _table(p, rows)}
    return {d / f"{name}.{f['ext']}": body for name, body in files.items()}


def _body(p: dict, n: int = 1) -> dict:
    return {_s(f["name"]): _value(f, n) for f in _fields(p["itf"])}


def _json(v) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _many(p: dict) -> list[dict]:
    return [_body(p, n) for n in range(1, _limit(p["itf"])[0] + 1)]


def _wiremock(d: pathlib.Path, p: dict) -> dict[pathlib.Path, bytes]:
    iid, path, method = p["id"], _s(p["itf"].get("path")) or f"/{p['id']}", _method(p["itf"])[0]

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
    if "件数" in p["needs"]:
        maps["many"] = {"priority": 1, "request": req("many"), "response": {"status": 200, "jsonBody": _many(p)}}
    times = _times(p["itf"])[0] if "再送" in p["needs"] else 0
    state = "Started"
    for k in range(1, times + 1):
        maps[f"retry-{k}"] = {"priority": 1, "scenarioName": f"{iid}-retry", "requiredScenarioState": state,
                              "newScenarioState": f"failed-{k}", "request": req("retry"), "response": {"status": 503}}
        state = f"failed-{k}"
    if times:
        maps[f"retry-{times + 1}"] = {"priority": 1, "scenarioName": f"{iid}-retry", "requiredScenarioState": state,
                                      "request": req("retry"), "response": {"status": 200, "jsonBody": _body(p)}}
    return {d / f"wiremock/mappings/{iid}-{name}.json": _json(body) for name, body in maps.items()}


def _caller(d: pathlib.Path, p: dict) -> dict[pathlib.Path, bytes]:
    body = _body(p)
    out = {"request-normal": body, "request-wrong-format": {"unknown": "x"}, "request-charset": {k: "髙﨑①" for k in body}}
    if "件数" in p["needs"]:
        out["request-many"] = _many(p)
    return {d / f"{name}.json": _json(v) for name, v in out.items()}


def assumed_line(plans: list[dict]) -> str:
    """仮に置いた値の数（合計と、外部 IF の本数）。"""
    return f"仮に置いた値 {sum(len(p['assumed']) for p in plans)} 件（外部 IF {len(plans)} 本のうち {sum(1 for p in plans if p['assumed'])} 本）"


def _readme(plans: list[dict]) -> str:
    lines = ["# 外部結合の相手の模擬", "",
             "`tools/partner_mock.py write` が外部 IF の原本（interfaces.yaml）から作った。手で直さず、原本を直して作り直す。", "",
             "```bash", "docker compose -f tests/external/mocks/compose.yaml up -d",
             "EXTERNAL_IF_MODE=mock uv run pytest tests/external   # 模擬の相手で回す", "```", "",
             "回した結果は、外部結合テストの原本（external-tests.yaml）のパターンの `ran` に `{with: 模擬, date: 回した日, result: 合格}` で残す。"
             "模擬で通っても本物の相手で確かめたことにはならない。本物の相手でまだのパターンは `tools/level_cover.py --counts` の未実施に出る。", "",
             "送る IF の置き場に書けないときは、手元の利用者の番号を渡して起こす: `MOCK_UID=$(id -u) MOCK_GID=$(id -g) docker compose …`。"
             "置き場と口は、この PC からだけつながる（127.0.0.1）。", "",
             f"## 原本に無い値（{assumed_line(plans)}）", "",
             "原本に無いので、模擬を動かすために仮に置いた。相手と決めて原本に書き、作り直す。仮の値で合格した分は、決まった後に回し直す。", "",
             *(["| 外部 IF | 決まっていないこと | 仮の値 | 理由 |", "|---|---|---|---|"] if any(p["assumed"] for p in plans) else ["仮の値は無い。"]),
             *[f"| {p['id']} | {a['item']} | {a['value']} | {a['why']} |" for p in plans for a in p["assumed"]], "",
             "## 模擬で確かめられること", "", "| 確かめられること | 理由 |", "|---|---|", *[f"| {a} | {b} |" for a, b in CAN], "",
             "## 模擬では確かめられないこと（本物の相手で確かめる）", "", "| 確かめられないこと | どう確かめるか |", "|---|---|",
             *[f"| {a} | {b} |" for a, b in CANNOT], "", "## IF ごとの模擬", ""]
    for p in plans:
        enc = p["encoding"] if p["encoding_decided"] else f"{p['encoding']}（仮。文字コードが原本で決まっていない。決まったら原本を直して作り直す）"
        port = "" if p["mock"] == "caller" else f"・Toxiproxy の口 {p['port']}"
        lines += [f"### {p['id']} {p['name']}（{p['mock']}・{p['direction']}・{enc}{port}）", "",
                  "| 観点 | 起こし方 |", "|---|---|", *[f"| {c['aspect']} | {c['how']} |" for c in p["cases"]], ""]
    return "\n".join(lines)


def _clean(out: pathlib.Path, keep: set[str]) -> None:
    """前に作った物のうち、今回は作らない物を消す。一覧に無い物（人が足した物）と、置き場の外を指す行は触らない。"""
    made = out / MADE
    for rel in made.read_text(encoding="utf-8").splitlines() if made.exists() else []:
        f = out / rel
        if rel and rel not in keep and f.resolve().is_relative_to(out.resolve()) and f.is_file():
            f.unlink()
            if f.parent != out and not any(f.parent.iterdir()):
                f.parent.rmdir()


def write(out: pathlib.Path, items: list[dict]) -> list[dict]:
    out = pathlib.Path(out)
    plans = plan(items)
    files: dict[pathlib.Path, bytes] = {}
    for p in plans:
        files |= _wiremock(out, p) if p["mock"] == "wiremock" else (_sftp_files if p["mock"] == "sftp" else _caller)(out / p["id"], p)
    sftp = [p for p in plans if p["mock"] == "sftp"]
    local = "127.0.0.1:"   # 合言葉が固定なので、ほかの PC からつながせない
    services = {
        "wiremock": {"image": IMAGES["wiremock"], "volumes": ["./wiremock:/home/wiremock"], "ports": [local + "8080:8080"]},
        "sftp": {"image": IMAGES["sftp"], "command": f"{SFTP_USER}:{SFTP_USER}:${{MOCK_UID:-1000}}:${{MOCK_GID:-1000}}",
                 "volumes": [f"./{p['id']}:/home/{SFTP_USER}/{p['id']}" for p in sftp], "ports": [local + "2222:22"]},
        "toxiproxy": {"image": IMAGES["toxiproxy"], "command": ["-host=0.0.0.0", "-config=/config/toxiproxy.json"],
                      "volumes": ["./toxiproxy.json:/config/toxiproxy.json:ro"],
                      "ports": [local + "8474:8474", *[f"{local}{p['port']}:{p['port']}" for p in plans if p["mock"] != "caller"]]},
    }
    tox = [{"name": p["id"], "listen": f"0.0.0.0:{p['port']}", "upstream": "sftp:22" if p["mock"] == "sftp" else "wiremock:8080",
            "enabled": True} for p in plans if p["mock"] != "caller"]
    files |= {out / "compose.yaml": ("# tools/partner_mock.py が作った（手で直さない）\n" + yaml.safe_dump({"services": services}, allow_unicode=True, sort_keys=False)).encode("utf-8"),
              out / "toxiproxy.json": _json(tox), out / "README.md": (_readme(plans) + "\n").encode("utf-8"), out / "wiremock/mappings/.keep": b""}
    names = {f.relative_to(out).as_posix() for f in files}
    _clean(out, names)
    for f, body in files.items():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)
    (out / MADE).write_text("\n".join(sorted(names)) + "\n", encoding="utf-8")
    return plans


def main(argv=None) -> int:
    import spec_check as SC
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("cmd", choices=["plan", "write"])
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    repo = SC.Repo(root, SC.Report())
    items = [x for x in (repo.d("interfaces.yaml") or {}).get("items") or [] if isinstance(x, dict)]
    if not plan(items):
        print("partner_mock: 外部 IF の一覧（docs/02-design/03-interfaces/interfaces.yaml）が無いか、1 本も無い。模擬は作らない")
        return 1
    plans = plan(items) if a.cmd == "plan" else write(root / OUT, items)
    for p in plans:
        print(f"{p['id']} {p['name']}: {p['mock']}（{p['direction']}・{p['encoding']}）")
        if a.cmd == "plan":
            for c in p["cases"]:
                print(f"  - {c['aspect']}: {c['how']}")
        for x in p["assumed"]:
            print(f"  - 仮: {x['item']} = {x['value']}（{x['why']}）")
    if a.cmd == "write":
        print(f"partner_mock: {len(plans)} 本の外部 IF の模擬を {OUT}/ に書いた")
    print(f"partner_mock: {assumed_line(plans)}。相手と決めて原本に書き、作り直す" if any(p["assumed"] for p in plans) else f"partner_mock: {assumed_line(plans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
