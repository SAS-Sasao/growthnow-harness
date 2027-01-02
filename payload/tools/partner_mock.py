#!/usr/bin/env python3
"""partner_mock — 外部結合の相手の模擬を、外部 IF の原本（interfaces.yaml。外部 IF 一覧 DOC-D15・IF 詳細設計書 DOC-D25）から作る。

相手の検証環境がまだ無い時期に、外部結合のシナリオを模擬の相手で回すための物を作る。
模擬で通っても本物の相手で確かめたことにはならない。回した相手は外部結合テストの原本のパターンの `ran` に残し、
`tools/level_cover.py --counts` が、本物でまだ（未実施）の数と、そのうち模擬で合格した数を出す。方法の台帳は MT-TS-16。

原本に書いていない値（文字コード・件数の上限・パスなど）は、模擬を動かすために仮の値を置き、「仮」として数と一緒に出す（plan・write・README）。
書いてあるかは、1 つに決まる書き方だけを決まっていると読む（候補が 2 つ・未定・仮と書いた物は決まっていない）。文を句に分け、知っている語を除いて
残りのある句は、読めない決まりが混ざっているので決まっていないと読む。決まっていると読んだ値も、元の文と並べて出す（黙って決めない）。
作った物は手で直さない。check と案件の検査（spec_check の LV2）が、原本から作り直した物と同じかを照らす。そのかわり、試験の確定（test_lock）の指紋からは外す。

  uv run python tools/partner_mock.py plan             # IF ごとの模擬の種類と、観点ごとに起こすこと（書かない）
  uv run python tools/partner_mock.py write            # tests/external/mocks/ に見本と WireMock の対応、docker/partner-mock/ に compose.yaml を書く
  uv run python tools/partner_mock.py check            # 作ってある模擬が、今の原本から作り直した物と同じか
  docker compose -f docker/partner-mock/compose.yaml up -d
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
import hashlib
import io
import json
import os
import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import level_cover as LC  # noqa: E402
import source_yaml as yaml  # noqa: E402

OUT = "tests/external/mocks"
COMPOSE = "docker/partner-mock/compose.yaml"   # 人がいない間の守り（.claude/hooks/_unattended.py）が docker compose に認める置き場
# 像の版（digest）・ライセンス・最後の更新
TOOLS = yaml.safe_load((pathlib.Path(__file__).resolve().parents[1] / "templates/standards/partner-mock-images.yaml").read_text(encoding="utf-8"))["items"]
IMAGES = {k: v["image"] for k, v in TOOLS.items()}
SFTP_USER = "partner"
PORT_BASE = 20001
TIMEOUT_MS = 60000   # 時間切れの見本（こちらの待ちの上限より長くする。待ちの上限は案件の方式設計で決める）
MANY_MAX = 100_000   # 件数の見本の行の数の上限（置き場は Git に入るので、これより大きい見本は作らない）
TIMES_MAX = 20       # 続けて失敗させる回数の上限
OVER_LIMIT = 10001   # 件数の上限が IF に書かれていないときの、上限を超える件数の見本
MADE = ".made"       # 作ったファイルの一覧（作り直すときに、要らなくなった物だけを消す。test_lock が、ここに載る物を確定の指紋から外す）
DIRECTIONS = ("送る", "受ける")
API_LIKE = re.compile(r"API|HTTP|REST|SOAP|GraphQL", re.I)
OPEN = re.compile(LC.UNDECIDED.pattern + r"|仮[。、（(の]|^仮|（仮）|候補|検討中", re.I)   # この語のある欄は、値が書いてあっても決まっていない

# ── 原本の文の読み方 ── 句に分け、下の語を順に取り除く。残り（KNOWN のほか）のある句は、読めない決まりが混ざっている。
SPLIT = re.compile(r"[。、;()\[\]【】・\n]|,(?!\d)")
ARI, NASHI = r"\s*(?:は|が)?\s*(?:あり|有り|ある|付き|つき)", r"\s*(?:は|が)?\s*(?:なし|無し|無い|ない)"
HEAD = r"(?:見出し|ヘッダー?)(?:\s*の?\s*行)?"
CALLS = r"(?=.*(?:呼[ばびぶんれ]|送[られっる]|届|通知|POST|取りに来))"
WORDS = [(topic, value, re.compile(rx, flags)) for topic, value, rx, flags in (
    ("eol", "\r\n", r"(?<![A-Z])CR\s*(?:[+/&-]|と)?\s*LF(?![A-Z])", re.I),
    ("eol", "\n", r"(?<![A-Z])LF(?![A-Z])", re.I),
    ("eol", "\r", r"(?<![A-Z])CR(?![A-Z])", re.I),
    ("bom", True, "BOM" + ARI, re.I), ("bom", False, "BOM" + NASHI, re.I),
    ("codec", "shift_jis", r"(?<![A-Z])(?:Shift[_ -]?JIS|SJIS)(?![-_ ]?[A-Z\d])", re.I),
    ("codec", "cp932", r"(?<![A-Z])(?:CP932|MS932|Windows-31J)(?![A-Z\d])", re.I),
    ("codec", "euc_jp", r"(?<![A-Z])EUC[-_ ]?JP(?![A-Z])", re.I),
    ("codec", "utf-8", r"(?<![A-Z])UTF-?8(?![A-Z\d])", re.I),
    ("codec", "", r"EBCDIC|UTF-?(?:16|32)\w*|ISO-?2022-?\w*", re.I),      # "" は、この道具では見本を作れない文字コード
    ("delim", "\t", r"(?<![A-Z])TAB(?![A-Z])|タブ", re.I), ("delim", ",", r"カンマ|コンマ", 0), ("delim", "", r"パイプ|縦棒|セミコロン|空白|スペース|\|", 0),
    ("shape", "csv", r"(?<![A-Z])CSV(?![A-Z])", re.I), ("shape", "tsv", r"(?<![A-Z])TSV(?![A-Z])", re.I), ("shape", "json", r"(?<![A-Z])JSON(?![A-Z])", re.I),
    ("shape", "", r"固定長|XML|EDI|全銀|Excel|SOAP", re.I),
    ("head", True, HEAD + ARI, 0), ("head", False, HEAD + NASHI, 0),
    ("limit", None, r"(?:上限|最大)(?:件数)?\s*(?:は|が|で|:)?\s*([\d,]+)\s*(?:件|行)(?:\s*(?:まで|以内|以下))?|([\d,]+)\s*(?:件|行)\s*(?:まで|以内|以下)", 0),
    *(("verb", v, rf"(?<![A-Za-z]){v}(?![A-Za-z])", 0) for v in ("GET", "POST", "PUT", "PATCH", "DELETE")),
    ("role", "wiremock", r"こちらから", 0), ("role", "caller", r"相手(?:から|が)" + CALLS, 0), ("role", "webhook", r"Webhook", re.I),
    ("way", "SFTP", r"(?<![A-Z])SFTP(?![A-Z])", re.I),
)]
AVERAGE = re.compile(r"(?:1\s*(?:日|回|時間)\s*の?)?\s*平均\s*[では]?\s*約?\s*[\d,]+\s*(?:件|行)")     # 平均の件数は上限ではない
EVERY = re.compile(r"\d+\s*(?:分|時間|日)\s*(?:ごと|おき)|毎(?:日|時|週|月|朝|晩)")                     # 件数の上限のある句では「1 日の上限」かもしれないので除かない
KNOWN = re.compile(r"1\s*(?:回|ファイル)(?:\s*あたり)?|ファイル形式|ファイル|形式|文字コード|改行コード|改行|区切り文字|区切り|見出し|件数|テキスト|データ|要求|応答|本文"
                   r"|(?<![A-Z])(?:Web ?API|REST|API|HTTPS?)(?![A-Z])"
                   r"|取りに行く|取りに来る|取る|取得する|置く|置かれる|受け渡す|受け渡し|受け取る|渡す|送られてくる|送られる|送ってくる|送る|送信|受信|受ける"
                   r"|呼び出される|呼び出す|呼ばれる|呼ぶ|届く|照会する|照会|問い合わせる|経由|口|です|とする|する|から|[のはがをでにと]|[\s「」:/]", re.I)


FIELDS = {"direction", "method", "format", "frequency", "note", "fields", "retry", "path"}      # 読む欄
SKIPPED = {"id", "name", "partner", "fn", "inquiry", "decided_by", "apis", "rerun", "status",   # 模擬の中身に効かない欄
           "errors"}                                                                             # 要る観点にだけ使う（中の数は読まない）


def readings(itf: dict) -> list[dict]:
    """原本の文（方式・形式・頻度・備考）を句に分けて読む。[{field, text, hits: [(項目, 値)], clean}]。
    clean は、知らない語が残らず、欄に未定・仮・候補の語も無い句。"""
    out = []
    for field in ("method", "format", "frequency", "note"):
        text = unicodedata.normalize("NFKC", _s(itf.get(field)))
        for part in (x.strip() for x in SPLIT.split(text)):
            rest, hits = AVERAGE.sub(" ", part), []
            for topic, value, rx in WORDS:
                for m in rx.finditer(rest):
                    hits.append((topic, int((m.group(1) or m.group(2)).replace(",", "") or 0) if topic == "limit" else value))
                rest = rx.sub(" ", rest)
            if not any(t == "limit" for t, _ in hits):
                rest = EVERY.sub(" ", rest)
            if part:
                out.append({"field": field, "text": part, "hits": hits, "clean": not KNOWN.sub("", rest) and not OPEN.search(text)})
    return out


def said(rows: list[dict], topic: str) -> tuple[list, bool, str]:
    """(書いてある値, 1 つに決まっているか, 元の文)。値が 1 つで、その値のある句が全部読めるときだけ決まっている。"""
    mine = [r for r in rows if any(t == topic for t, _ in r["hits"])]
    vals = list(dict.fromkeys(v for r in mine for t, v in r["hits"] if t == topic))
    return vals, len(vals) == 1 and all(r["clean"] for r in mine), "／".join(r["text"] for r in mine)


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


def kind_of(itf: dict) -> tuple[str, bool]:
    """(模擬の種類, 原本で決まっているか)。方式（method）がファイルか API のどちらか 1 つに読めるときだけ決まっている。API をどちらが呼ぶかは caller_of。"""
    method, fmt = _s(itf.get("method")), _s(itf.get("format"))
    api = bool(API_LIKE.search(method))
    file_ = bool(LC.FILE_LIKE.search(re.sub(r"XML|CSV|TSV", "", method, flags=re.I) if api else method))   # API の XML・CSV は本文の形
    decided = file_ != api and not OPEN.search(method)
    if file_ or (not api and LC.FILE_LIKE.search(fmt)):
        return "sftp", decided
    return caller_of(itf)[0], decided


def caller_of(itf: dict) -> tuple[str, bool, str]:
    """(API を呼ぶのが こちら wiremock・相手 caller, 決まっているか, 元の文)。受ける IF は、書いていなければ決まらない（こちらから取りに行くことも、相手が送ってくることもある）。"""
    rows, recv = readings(itf), "受" in _s(itf.get("direction"))
    vals, ok, text = said(rows, "role")
    vals = list(dict.fromkeys(("caller" if recv else "wiremock") if v == "webhook" else v for v in vals))
    if vals:
        return vals[0], ok and len(vals) == 1, text
    return ("wiremock" if not recv or said(rows, "verb")[0] == ["GET"] else "caller"), not recv, f"向き {_s(itf.get('direction'))}"


def encoding_of(itf: dict) -> tuple[str, bool]:
    """(Python の文字コードの名前, 原本で決まっているか)。決まっていなければ、書いてある物か UTF-8 を仮に使う。UTF-8 は BOM の有無まで書いてあるときだけ決まっている。"""
    rows = readings(itf)
    (names, ok, _), (boms, bom_ok, _) = said(rows, "codec"), said(rows, "bom")
    name = next((n for n in names if n), "utf-8")
    if name == "utf-8":
        return ("utf-8-sig" if boms == [True] else "utf-8"), ok and bool(names[0]) and bom_ok
    return name, ok and bool(names[0]) and not boms


def _fields(itf: dict) -> list[dict]:
    out = []
    for f in _list(itf.get("fields")):
        out.append(f if isinstance(f, dict) else {"name": _s(f)})
    return [f for f in out if _s(f.get("name"))] or [{"name": "ID", "type": "int"}, {"name": "VALUE", "type": "int"}]


INERT = {"name", "type", "required", "to", "maps_to", "convert", "id", "label"}   # 見本の値に効かない、項目の欄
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
    """桁と値の並びが決まる型か。ほかの欄（形・備考など）がある項目は、読めない決まりが残るので決まらない。"""
    m = TYPE.match(_s(f.get("type")))
    if not m or any(_s(v) for k, v in f.items() if k not in INERT):
        return False
    base, arg = m.group(1).lower(), _s(m.group(2))
    if base == "enum":
        return bool(arg) and not re.search(r"[・/、|:：=→]|など|ほか|…", arg)
    if base in ("integer", "int"):
        return not arg or bool(re.fullmatch(r"[1-9]\d*", arg))
    return bool(re.fullmatch(r"[1-9]\d*" + (r"(?:\s*,\s*\d+)?" if base in ("number", "decimal") else ""), arg))


def _is_text(f: dict) -> bool:
    return bool(re.match(r"(string|char|varchar)\b", _s(f.get("type")), re.I))


def _gaiji(f: dict, n: int = 1) -> str:
    """外字の見本の値。文字の項目だけに、桁に収めて入れる（数の項目に入れると、文字コードでなく型の誤りで落ちる）。"""
    size = re.search(r"\d+", _s(f.get("type")))
    return "髙﨑①"[:int(size.group()) if size else None] if _is_text(f) else _value(f, n)


def _limit(itf: dict) -> tuple[int, bool]:
    """(上限を超える件数の見本の行の数, 原本で決まっているか)。1 回の上限と読める件数が 1 つのときだけ決まっている（平均・1 日の件数は読まない）。"""
    vals, ok, _ = said(readings(itf), "limit")
    n = max(vals or [0]) + 1 if any(vals) else OVER_LIMIT
    return min(n, MANY_MAX), ok and 1 < n <= MANY_MAX and any(vals)


def _times(itf: dict) -> tuple[int, bool]:
    """(失敗させる回数, 原本で決まっているか)。回数が 1 つの数で書いてあるときだけ決まっている。"""
    r = itf.get("retry")
    m = re.fullmatch(r"(\d+)\s*回?", unicodedata.normalize("NFKC", _s(r.get("times")))) if isinstance(r, dict) else None
    n = int(m.group(1)) if m else 0
    return (n, True) if 1 <= n <= TIMES_MAX else (1, False)


def _form(itf: dict) -> dict:
    """受けるファイルの形: 区切り・拡張子・見出しの行・改行と、それぞれが原本で決まっているか・元の文。"""
    rows = readings(itf)
    (shapes, s_ok, s_text), (seps, d_ok, d_text) = said(rows, "shape"), said(rows, "delim")
    (heads, h_ok, h_text), (eols, e_ok, e_text) = said(rows, "head"), said(rows, "eol")
    ext = "tsv" if shapes == ["tsv"] or (not shapes and seps == ["\t"]) else "csv"
    sep = seps[0] if len(seps) == 1 and seps[0] else ("\t" if ext == "tsv" else ",")
    ok = (s_ok and shapes[0] in ("csv", "tsv") or (not shapes and seps == ["\t"])) and (d_ok or not seps) and seps != [""] and not (ext == "tsv" and sep != "\t")
    return {"ext": ext, "delimiter": sep, "form_ok": ok, "form": ext.upper() + ("（区切りはタブ）" if ext == "csv" and sep == "\t" else ""),
            "form_text": "／".join(dict.fromkeys(x for x in (s_text, d_text) if x)),
            "head": heads != [False], "head_ok": h_ok, "head_text": h_text, "eol": eols[0] if len(eols) == 1 else "\r\n", "eol_ok": e_ok, "eol_text": e_text}


NAME = r"[^\W\d][\w-]*"
CHARS = r"(?:[A-Za-z0-9._~@-]|(?<!/):|\{" + NAME + r"\})+"
PATH = re.compile(rf"(?:(?P<verb>GET|POST|PUT|PATCH|DELETE)\s+)?(?:https?://[A-Za-z0-9.:-]+)?(?P<path>/|(?:/{CHARS})+/?)(?:\?(?P<query>\S+))?")
QUERY = re.compile(rf"(?P<key>[\w.-]+)=(?:(?P<value>[A-Za-z0-9._~-]+)|\{{{NAME}\}})")


def _path(itf: dict) -> tuple[dict, bool, str]:
    """(WireMock の要求の対応, 読めたか, パスの前に書いたメソッド)。`{名前}` は区切り 1 つ分の値に一致する urlPathTemplate（WireMock 3）、`?` の後は queryParameters にする。
    読めない形（`:id`・`<id>`・`*`・RFC 6570 の演算子など）は、そのままの字を待つ対応を作らず、仮のパスにする。"""
    lost = {"urlPath": f"/{_s(itf.get('id'))}"}, False, ""
    m = PATH.fullmatch(_s(itf.get("path")))
    if not m or any(x in (".", "..") for x in m.group("path").split("/")):
        return lost
    got: dict = {"urlPathTemplate" if "{" in m.group("path") else "urlPath": m.group("path")}
    if m.group("query"):
        pairs = [QUERY.fullmatch(x) for x in m.group("query").split("&")]
        if not all(pairs) or len({x["key"] for x in pairs}) != len(pairs):
            return lost
        got["queryParameters"] = {x["key"]: {"equalTo": x["value"]} if x["value"] else {"matches": ".+"} for x in pairs}
    return got, True, m.group("verb") or ""


def _method(itf: dict) -> tuple[str, bool, str]:
    vals, ok, text = said(readings(itf), "verb")
    verb = _path(itf)[2]
    if verb:
        vals, ok, text = list(dict.fromkeys([*vals, verb])), ok or not vals, "／".join(x for x in (text, _s(itf.get("path"))) if x)
    return (vals[0], True, text) if ok and len(vals) == 1 else ("ANY", False, text)


def _same_request(a: dict, b: dict) -> bool:
    """2 本の API の要求が、どちらの対応にも当たりうるか。"""
    pa, pb = _path(a)[0], _path(b)[0]
    xs, ys = ((p.get("urlPath") or p["urlPathTemplate"]).split("/") for p in (pa, pb))
    verbs = {_method(a)[0], _method(b)[0]}
    return (len(verbs) == 1 or "ANY" in verbs) and len(xs) == len(ys) and all(x == y or "{" in x + y for x, y in zip(xs, ys))


def judged(itf: dict, needs: list[str]) -> tuple[list[dict], list[dict]]:
    """(原本から読んだ値 [{item, value, source}], 原本に無いか読めないので仮に置いた値 [{item, value, why}])。
    模擬が使う値は、必ずどちらか片方に出す（黙って決めない）。"""
    read: list[dict] = []
    out: list[dict] = []
    rows, used = readings(itf), {"codec", "bom"}

    def put(ok: bool, item: str, value: str, why: str, source: str = "") -> None:
        if ok:
            read.append({"item": item, "value": value, "source": source or "（書いていない）"})
        else:
            out.append({"item": item, "value": value, "why": why + (f"。原本は「{source}」" if source else "")})

    def unread() -> None:
        """どの値にも読めなかった句。方式と形式の分は仮に数える。"""
        left = [r["text"] for r in rows if r["field"] in ("method", "format") and not any(t in used for t, _ in r["hits"]) and (r["hits"] or not r["clean"])]
        if left:
            out.append({"item": "読めない記述", "value": "模擬に入れていない", "why": "道具が読めない決まりがある。原本は「" + "／".join(left) + "」"})

    kind, kind_ok = kind_of(itf)
    method, way = _s(itf.get("method")), _s(itf.get("direction"))
    label = "ファイルの受け渡し" if kind == "sftp" else "API"
    put(kind_ok, "模擬の種類", label, "方式（method）が、ファイルか API のどちらか 1 つに読めない", method)
    put(way in DIRECTIONS, "向き", "受ける" if "受" in way else "送る", f"向き（direction）が {'・'.join(DIRECTIONS)} のどちらでもない", way)
    named = ("key", "path") if kind == "sftp" else ()      # ファイルの IF で、置き場とファイルの名前を書く欄
    if left := [k for k, v in itf.items() if v and k not in FIELDS | SKIPPED | set(named)]:
        put(False, "読めない欄", "模擬に入れていない", f"道具が読まない欄（{'・'.join(left)}）に書いてある")
    enc, enc_ok = encoding_of(itf)
    (codecs, _, codec_text), (boms, _, bom_text) = said(rows, "codec"), said(rows, "bom")
    enc_text = "／".join(dict.fromkeys(x for x in (codec_text, bom_text) if x))
    if kind == "sftp":
        used.add("way")
        vals, ok, text = said(rows, "way")
        put(ok, "受け渡しの手段", "SFTP（相手の側の置き場）", "受け渡しの手段が SFTP と読めない（FTP・共有フォルダなどの模擬は作らない）", text or method)
        names = "／".join(_s(itf.get(k)) for k in named if itf.get(k))
        put(not names, "置き場とファイルの名前", f"/{_s(itf.get('id'))} の下。受ける見本は normal.csv など", "置き場とファイルの名前は、模擬の決まった名前を使う", names)
        put(enc_ok, "文字コード", enc, "文字コードが 1 つに決まらないか、UTF-8 の BOM の有無が書いていないか、この道具で作れない", enc_text)
        if "受" not in way:
            return read, out   # 送る IF は置き場を空けて待つだけで、中身を作らない
        used |= {"shape", "delim", "head", "eol"}
        f = _form(itf)
        put(f["form_ok"], "ファイルの形", f["form"], "形式（format）が CSV か TSV の 1 つに決まっていない（固定長・XML などの見本は作れない）", f["form_text"])
        put(f["head_ok"], "見出しの行", "あり" if f["head"] else "なし", "見出しの行の有無が 1 つに読めない", f["head_text"])
        put(f["eol_ok"], "改行コード", {"\n": "LF", "\r": "CR"}.get(f["eol"], "CRLF"), "改行コードが 1 つに読めない", f["eol_text"])
    else:
        used |= {"role", "shape"}
        _, ok, text = caller_of(itf)
        put(ok, "呼ぶ側", "こちら" if kind == "wiremock" else "相手", "こちらから呼ぶか、相手から呼ばれるかが読めない（「こちらから呼ぶ」か「相手から呼ばれる」と書く）", text)
        put(_json_enc(itf), "文字コード", "utf-8", "API の見本は JSON（BOM の無い UTF-8）だけを作る", enc_text or "JSON は UTF-8（RFC 8259 の 8.1）")
    fields = _fields(itf)
    names = [_s(x.get("name") if isinstance(x, dict) else x) for x in _list(itf.get("fields"))]
    names = [x for x in names if x]
    put(bool(names) and len(set(names)) == len(names), "項目", "・".join(_s(f["name"]) for f in fields), "項目の対応（fields）が無いか、同じ名前が 2 つある", "項目の対応（fields）" if names else "")
    if names:
        loose = [_s(f["name"]) for f in fields if not _typed(f)]
        put(not loose, "項目の型", ("・".join(loose) + " を文字か YYYY-MM-DD の日付で作る") if loose else "型と桁のとおり", "型・桁（type）が無いか、桁か値の並べ方が決まらない",
            "" if loose else "・".join(_s(f.get("type")) for f in fields))
    if "件数" in needs:
        used.add("limit")
        n, ok = _limit(itf)
        put(ok, "件数の上限", f"{n - 1:,} 件", f"1 回の上限の件数が 1 つに読めないか、見本の大きさの上限（{MANY_MAX:,} 行）を超える", said(rows, "limit")[2])
    if kind != "sftp":
        shapes, ok, text = said(rows, "shape")
        put(ok and shapes == ["json"], "本文の形", "JSON", "要求と応答の形が JSON と読めない", text)
    if kind == "wiremock":
        used.add("verb")
        url, ok, _ = _path(itf)
        put(ok, "パス", "".join([url.get("urlPath") or url.get("urlPathTemplate"), *(f" {k}={v.get('equalTo', '何でも')}" for k, v in url.get("queryParameters", {}).items())]),
            "API のパス（path）が無いか、WireMock の対応に直せない形", _s(itf.get("path")))
        verb, ok, text = _method(itf)
        put(ok, "メソッド", verb if ok else "どれでも受ける", "GET・POST などが 1 つに読めない", text)
        put(False, "エラーの番号", "形の誤り 400・失敗 503（正常は 200）", "相手が返す番号は原本の項目に無い。相手の仕様書と照らす")
        put(False, "時間切れの長さ", f"{TIMEOUT_MS // 1000} 秒", "こちらが待つ上限は原本の項目に無い。方式設計の上限より長いかを確かめる")
        put(False, "応答の項目", "項目の対応（fields）をそのまま返す", "要求と応答の項目を分けて書く欄が原本に無い。相手の仕様書と照らす")
        r = itf.get("retry")
        times = _s(r.get("times")) if isinstance(r, dict) else ""
        why = f"再送の回数（retry.times）が 1〜{TIMES_MAX} の 1 つの数でない"
        if "再送" in needs:
            k, ok = _times(itf)
            put(ok, "再送の回数", f"{k} 回失敗した後に通る", why, times)
        elif times not in ("", "0"):
            put(False, "再送の回数", "再送の見本を作らない", why, times)
    if kind != "sftp" and "文字コード" in needs and not any(_is_text(f) for f in fields):
        put(False, "外字の見本", "外字を入れない", "文字の型の項目が無い")
    unread()
    return read, out


def _json_enc(itf: dict) -> bool:
    """API の見本（BOM の無い UTF-8）と食い違う書き方が原本に無いか。"""
    rows = readings(itf)
    (names, ok, _), (boms, bom_ok, _) = said(rows, "codec"), said(rows, "bom")
    return (not names or ok and names == ["utf-8"]) and (not boms or bom_ok and boms == [False])


def plan(items: list[dict]) -> list[dict]:
    """[{id, name, mock, direction, encoding, read: [{item, value, source}], assumed: [{item, value, why}], unused: [備考の句], cases: [{aspect, name, how}]}]。観点は level_cover.needs_of と同じ導き方。"""
    out = []
    for i, itf in enumerate([x for x in items if isinstance(x, dict) and _s(x.get("id"))]):      # 削除の行も数えて、後ろの口の番号を変えない
        if _s(itf.get("status")) == "削除":
            continue
        iid, mock, port = _s(itf["id"]), kind_of(itf)[0], PORT_BASE + i
        enc, decided = encoding_of(itf)
        if mock != "sftp":   # API の見本は JSON で、JSON は UTF-8（RFC 8259 の 8.1）
            enc, decided = "utf-8", _json_enc(itf)
        recv = "受" in _s(itf.get("direction"))
        cases, needs, x = [], LC.needs_of(itf), _form(itf)["ext"]
        read, assumed = judged(itf, needs)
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
                    "encoding": enc, "encoding_decided": decided, "port": port, "cases": cases, "itf": itf, "needs": needs, "read": read, "assumed": assumed,
                    "unused": [r["text"] for r in readings(itf) if r["field"] in ("note", "frequency") and not r["clean"]]})
    for p in (apis := [p for p in out if p["mock"] == "wiremock"]):
        if same := [q["id"] for q in apis if q is not p and _same_request(p["itf"], q["itf"])]:
            p["assumed"].append({"item": "要求の見分け", "value": "後から読んだ対応が当たる", "why": f"{'・'.join(same)} と同じ要求になり、どちらの応答が返るか決まらない"})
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
    bad = b"\xff\xfe\xfd" if p["encoding"].startswith("utf-8") else b"\x82\xff\x82\xff"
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
    iid, url, method = p["id"], _path(p["itf"])[0], _method(p["itf"])[0]

    def req(case: str | None) -> dict:
        r: dict = {"method": method, **url}
        if case:
            r["headers"] = {"X-Mock-Case": {"equalTo": case}}
        return r

    maps = {
        "normal": {"priority": 10, "request": req(None), "response": {"status": 200, "jsonBody": _body(p)}},
        "format": {"priority": 1, "request": req("format"), "response": {"status": 400, "jsonBody": {"error": "形が違う（模擬）"}}},
        "reset": {"priority": 1, "request": req("reset"), "response": {"fault": "CONNECTION_RESET_BY_PEER"}},
        "timeout": {"priority": 1, "request": req("timeout"), "response": {"status": 200, "fixedDelayMilliseconds": TIMEOUT_MS}},
        "charset": {"priority": 1, "request": req("charset"),
                    "response": {"status": 200, "jsonBody": {_s(f["name"]): _gaiji(f) for f in _fields(p["itf"])}}},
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
    out = {"request-normal": body, "request-wrong-format": {"unknown": "x"}, "request-charset": {_s(f["name"]): _gaiji(f) for f in _fields(p["itf"])}}
    if "件数" in p["needs"]:
        out["request-many"] = _many(p)
    return {d / f"{name}.json": _json(v) for name, v in out.items()}


def assumed_line(plans: list[dict]) -> str:
    """仮に置いた値の数（合計と、外部 IF の本数）。"""
    return f"仮に置いた値 {sum(len(p['assumed']) for p in plans)} 件（外部 IF {len(plans)} 本のうち {sum(1 for p in plans if p['assumed'])} 本）"


def _cell(v: str) -> str:
    return _s(v).replace("|", "\\|").replace("\n", " ")


def port_var(iid: str) -> str:
    return "MOCK_PORT_" + re.sub(r"\W", "_", iid, flags=re.A)


def _readme(plans: list[dict]) -> str:
    ports = [("WireMock", "MOCK_PORT_API", 8080), ("SFTP の置き場", "MOCK_PORT_SFTP", 2222), ("Toxiproxy の操作", "MOCK_PORT_PROXY", 8474),
             *((f"{p['id']}（Toxiproxy を通す口）", port_var(p["id"]), p["port"]) for p in plans if p["mock"] != "caller")]
    lines = ["# 外部結合の相手の模擬", "",
             "`tools/partner_mock.py write` が外部 IF の原本（interfaces.yaml）から作った。手で直さず、原本を直して作り直す。", "",
             "```bash", f"docker compose -f {COMPOSE} up -d",
             "EXTERNAL_IF_MODE=mock uv run pytest tests/external   # 模擬の相手で回す", "```", "",
             "回した結果は、外部結合テストの原本（external-tests.yaml）のパターンの `ran` に `{with: 模擬, date: 回した日, result: 合格}` で残す。"
             "模擬で通っても本物の相手で確かめたことにはならない。本物の相手でまだのパターンは `tools/level_cover.py --counts` の未実施に出る。", "",
             "送る IF の置き場に書けないときは、手元の利用者の番号を渡して起こす: `MOCK_UID=$(id -u) MOCK_GID=$(id -g) docker compose …`。"
             "置き場と口は、この PC からだけつながる（127.0.0.1）。", "",
             "再送の見本（X-Mock-Case: retry）は、1 回通すと成功のままになる。次に回す前に戻す: `curl -X POST http://127.0.0.1:8080/__admin/scenarios/reset`", "",
             "compose の組の名前は案件ごとに違う。同じ案件を 2 つの場所で同時に起こすときは、`COMPOSE_PROJECT_NAME` と、下の口の番号を環境変数で変える。", "",
             "| 口 | 環境変数 | 既定 |", "|---|---|---|", *[f"| {a} | {b} | {c} |" for a, b, c in ports], "",
             f"## 原本に無い値（{assumed_line(plans)}）", "",
             "原本に無いので、模擬を動かすために仮に置いた。相手と決めて原本に書き、作り直す。仮の値で合格した分は、決まった後に回し直す。", "",
             *(["| 外部 IF | 決まっていないこと | 仮の値 | 理由 |", "|---|---|---|---|"] if any(p["assumed"] for p in plans) else ["仮の値は無い。"]),
             *[f"| {p['id']} | {a['item']} | {_cell(a['value'])} | {_cell(a['why'])} |" for p in plans for a in p["assumed"]], "",
             "## 模擬で確かめられること", "", "| 確かめられること | 理由 |", "|---|---|", *[f"| {a} | {b} |" for a, b in CAN], "",
             "## 模擬では確かめられないこと（本物の相手で確かめる）", "", "| 確かめられないこと | どう確かめるか |", "|---|---|",
             *[f"| {a} | {b} |" for a, b in CANNOT], "", "## IF ごとの模擬", ""]
    for p in plans:
        enc = p["encoding"] if p["encoding_decided"] else f"{p['encoding']}（仮。文字コードが原本で決まっていない。決まったら原本を直して作り直す）"
        port = "" if p["mock"] == "caller" else f"・Toxiproxy の口 {p['port']}"
        lines += [f"### {p['id']} {p['name']}（{p['mock']}・{p['direction']}・{enc}{port}）", "",
                  "| 観点 | 起こし方 |", "|---|---|", *[f"| {c['aspect']} | {c['how']} |" for c in p["cases"]], "",
                  "原本から読んだ値（読み違いが無いか、元の文と見比べる）:", "", "| 項目 | 読んだ値 | 元の文 |", "|---|---|---|",
                  *[f"| {a['item']} | {_cell(a['value'])} | {_cell(a['source'])} |" for a in p["read"]], "",
                  *([f"備考と頻度のうち、模擬に入れていない文: {'／'.join(p['unused'])}", ""] if p["unused"] else [])]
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


def project_name(project: dict | None) -> str:
    """compose の組の名前。案件ごとに変え、同じ PC のほかの案件の模擬を止めたり作り替えたりしない。使える字は小文字の英数字と - _ だけ。"""
    keys = [x for x in (_s((project or {}).get(k)) for k in ("repo", "name")) if x and "{{" not in x]
    if not keys:
        return "partner-mock"
    slug = re.sub(r"[^a-z0-9]+", "-", keys[0].split("/")[-1].lower()).strip("-")[:30]
    return "-".join(x for x in ("partner-mock", slug, hashlib.sha256("\n".join(keys).encode("utf-8")).hexdigest()[:8]) if x)


def build(out: pathlib.Path, items: list[dict], compose: pathlib.Path, project: dict | None) -> tuple[list[dict], dict[pathlib.Path, bytes]]:
    """(plan, {書くファイル: 中身})。同じ原本からは、いつも同じ中身を作る。"""
    here = os.path.relpath(out, compose.parent)   # compose のファイルから見た、見本の置き場
    plans = plan(items)
    if bad := [p["id"] for p in plans if not re.fullmatch(r"[\w-]+", p["id"])]:
        raise SystemExit(f"partner_mock: 外部 IF の ID「{bad[0]}」は置き場の名前に使えない。原本を直す")
    files: dict[pathlib.Path, bytes] = {}
    for p in plans:
        files |= _wiremock(out, p) if p["mock"] == "wiremock" else (_sftp_files if p["mock"] == "sftp" else _caller)(out / p["id"], p)
    sftp = [p for p in plans if p["mock"] == "sftp"]

    def port(var: str, n: int, to: int) -> str:
        return f"127.0.0.1:${{{var}:-{n}}}:{to}"   # 合言葉が固定なので、ほかの PC からつながせない（変えられるのは番号だけ）

    services = {
        "wiremock": {"image": IMAGES["wiremock"], "volumes": [f"{here}/wiremock:/home/wiremock"], "ports": [port("MOCK_PORT_API", 8080, 8080)]},
        "sftp": {"image": IMAGES["sftp"], "command": f"{SFTP_USER}:{SFTP_USER}:${{MOCK_UID:-1000}}:${{MOCK_GID:-1000}}",
                 "volumes": [f"{here}/{p['id']}:/home/{SFTP_USER}/{p['id']}" for p in sftp], "ports": [port("MOCK_PORT_SFTP", 2222, 22)]},
        "toxiproxy": {"image": IMAGES["toxiproxy"], "command": ["-host=0.0.0.0", "-config=/config/toxiproxy.json"],
                      "volumes": [f"{here}/toxiproxy.json:/config/toxiproxy.json:ro"],
                      "ports": [port("MOCK_PORT_PROXY", 8474, 8474), *[port(port_var(p["id"]), p["port"], p["port"]) for p in plans if p["mock"] != "caller"]]},
    }
    tox = [{"name": p["id"], "listen": f"0.0.0.0:{p['port']}", "upstream": "sftp:22" if p["mock"] == "sftp" else "wiremock:8080",
            "enabled": True} for p in plans if p["mock"] != "caller"]
    doc = {"name": project_name(project), "services": services}
    keep = {p["id"]: sorted(f.name for f in files if f.parent == out / p["id"]) for p in sftp}
    files |= {compose: ("# tools/partner_mock.py が作った（手で直さない）\n" + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)).encode("utf-8"),
              out / "toxiproxy.json": _json(tox), out / "README.md": (_readme(plans) + "\n").encode("utf-8"), out / "wiremock/mappings/.keep": b"",
              out / "wiremock/__files/.keep": b"",        # 無いと、起こした WireMock が自分で作り、Git に入る置き場に余計な物が残る
              out / ".gitattributes": b"* -text\n",      # 改行も見本の中身なので、Git に変えさせない
              out / ".gitignore": "".join(["# 置き場にアプリが置いた物と、取り込んで移した見本は入れない\n", *(f"/{i}/*\n" + "".join(f"!/{i}/{n}\n" for n in ns) for i, ns in keep.items())]).encode("utf-8")}
    names = {f.relative_to(out).as_posix() for f in files if f.is_relative_to(out)}
    return plans, files | {out / MADE: ("\n".join(sorted(names)) + "\n").encode("utf-8")}


def write(out: pathlib.Path, items: list[dict], compose: pathlib.Path | None = None, project: dict | None = None) -> list[dict]:
    """out に見本・対応・README を、compose（無ければ out の中）に docker compose のファイルを書く。"""
    out = pathlib.Path(out)
    plans, files = build(out, items, compose or out / "compose.yaml", project)
    _clean(out, {f.relative_to(out).as_posix() for f in files if f.is_relative_to(out)})
    for f, body in files.items():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)
    return plans


def _rows_of(repo) -> list[dict]:
    return [x for x in (repo.d("interfaces.yaml") or {}).get("items") or [] if isinstance(x, dict)]


def drift(repo) -> list[tuple[str, str]]:
    """[(場所, 中身)]。模擬の置き場の中身が、今の原本から作り直した物と、ファイルの集まりごと同じか。模擬を作っていない案件は空。
    作った物は試験の確定の指紋から外れるので、手で期待に合わせて書き換えた・足した模擬をここで止める。通すのは、アプリが動いて変わる所だけ:
    受けるファイルの IF の見本を取り込んで消した・移した（中身が作った見本と同じ物だけ）・送るファイルの IF の置き場に置いた。"""
    out, compose = repo.root / OUT, repo.root / COMPOSE
    now = {f for f in out.rglob("*") if f.is_symlink() or f.is_file()}
    dirs = {"wiremock", *(_s(x.get("id")) for x in _rows_of(repo))}
    if not compose.exists() and not any(f.relative_to(out).parts[0] in dirs or re.fullmatch(id_shapes.of("IF"), f.relative_to(out).parts[0]) or f.name in (MADE, "toxiproxy.json") for f in now):
        return []      # 手で README だけを置いた案件も、作っていないと見る
    again = "原本（interfaces.yaml）から作り直した物と違う模擬。手で直さず、原本を直して uv run python tools/partner_mock.py write で作り直す"
    try:
        plans, files = build(out, _rows_of(repo), compose, repo.project)
    except SystemExit as e:
        return [(OUT, f"{e}。模擬を作り直せない")]
    sent = {out / p["id"] for p in plans if p["mock"] == "sftp" and "受" not in p["direction"]}
    taken = {out / p["id"]: {body for f, body in files.items() if f.parent == out / p["id"]} for p in plans if p["mock"] == "sftp" and "受" in p["direction"]}
    bad: dict[str, list[pathlib.Path]] = {"中身が違う": [], "足りない": [], "道具が作っていない（人の見本は tests/external/ の試験の側に置く）": []}
    differ, lack, extra = bad.values()
    for f, body in files.items():
        if not f.is_file():
            if f.parent not in taken:
                lack.append(f)
        elif f.is_symlink() or (f.read_bytes().replace(b"\r\n", b"\n") if f == compose else f.read_bytes()) != body:
            differ.append(f)
    for f in sorted(now - set(files)):
        home = out / f.relative_to(out).parts[0]
        if f.is_symlink() or not (home in sent or home in taken and f.read_bytes() in taken[home]):
            extra.append(f)
    rows = [f"{why}: {', '.join(f.relative_to(repo.root).as_posix() for f in fs[:5])}{f' ほか {len(fs) - 5} 件' if len(fs) > 5 else ''}" for why, fs in bad.items() if fs]
    first = next((fs[0] for fs in bad.values() if fs), None)
    return [(first.relative_to(repo.root).as_posix(), f"{again}。{'。'.join(rows)}")] if first else []


def main(argv=None) -> int:
    import spec_check as SC
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("cmd", choices=["plan", "write", "check"])
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    repo = SC.Repo(root, SC.Report())
    if a.cmd == "check":
        bad = drift(repo)
        for where, msg in bad:
            print(f"partner_mock: {where}: {msg}")
        print("partner_mock: 作り直した物と違う模擬は無い" if not bad else "partner_mock: 模擬が原本と食い違う")
        return 1 if bad else 0
    items = _rows_of(repo)
    if not plan(items):
        print("partner_mock: 外部 IF の一覧（docs/02-design/03-interfaces/interfaces.yaml）が無いか、1 本も無い。模擬は作らない")
        return 1
    plans = plan(items) if a.cmd == "plan" else write(root / OUT, items, root / COMPOSE, repo.project)
    for p in plans:
        print(f"{p['id']} {p['name']}: {p['mock']}（{p['direction']}・{p['encoding']}）")
        if a.cmd == "plan":
            for c in p["cases"]:
                print(f"  - {c['aspect']}: {c['how']}")
            for x in p["read"]:
                print(f"  - 読んだ: {x['item']} = {x['value']}（元の文「{x['source']}」）")
            for x in p["unused"]:
                print(f"  - 備考と頻度のうち、模擬に入れていない文: {x}")
        for x in p["assumed"]:
            print(f"  - 仮: {x['item']} = {x['value']}（{x['why']}）")
    if a.cmd == "write":
        print(f"partner_mock: {len(plans)} 本の外部 IF の模擬を {OUT}/ と {COMPOSE} に書いた")
    print(f"partner_mock: {assumed_line(plans)}。相手と決めて原本に書き、作り直す" if any(p["assumed"] for p in plans) else f"partner_mock: {assumed_line(plans)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
