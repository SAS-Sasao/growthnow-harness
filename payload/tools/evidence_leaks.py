#!/usr/bin/env python3
"""evidence_leaks — 証跡の値に、伏せていない秘密と個人の情報が残っていないかを見つける（tools/evidence_capture.py の leaks が使う）。

伏せる側（evidence_capture.scrub）とは別の作りにする。同じ関数で両方を見ると、伏せ漏れを見つけられないためである。
伏せる側は「名前の後ろの値を置き換える」。こちらは文字を語に切り、「秘密の名前の次に来る値が、伏せ字か、値でない言葉か」と、
「伏せ字のすぐ後ろに値が続いていないか」と、「値そのものの形（メール・電話・鍵）」を見る。名前の一覧も別に持つ。
"""
from __future__ import annotations

import itertools
import re
import urllib.parse

MASKED = "＊伏せ＊"
# 秘密の名前。語（_・-・.・大文字の境で切った物）の並びで見る
SECRET_WORDS = {"password", "passwd", "passphrase", "pwd", "secret", "token", "credential", "credentials", "cookie", "authorization", "jwt", "session", "signature",
                "phpsessid", "jsessionid", "sessid", "sessionid", "otp", "totp", "cvv", "csrf", "xsrf", "ssn"}
SECRET_PAIRS = {("api", "key"), ("access", "key"), ("private", "key"), ("account", "key"), ("auth", "key"), ("signing", "key"), ("encryption", "key"), ("connect", "sid"),
                ("login", "id"), ("login", "name"), ("login", "user"), ("user", "id"), ("user", "name"), ("user", "account"),
                *((who, what) for who in ("employee", "staff", "emp") for what in ("no", "number", "code", "cd", "id")),
                *((who, what) for who in ("shain", "tanto") for what in ("no", "number", "code", "cd")),
                ("recovery", "code"), ("verification", "code"), ("security", "code")}
ALONE = {"refresh", "bearer"}   # その名前だけのときに秘密（refresh_interval は違う）
ENDS = ("token", "secret", "password", "csrf", "cookie")   # 区切り無しでつないだ名前（accesstoken）の終わり
JAPANESE = re.compile(r"(?:ログイン|サインイン|ユーザー?|利用者)の?[ 　]?(?:ID|ＩＤ|名|アカウント)|(?:社員|従業員|職員|スタッフ)の?[ 　]?(?:番号|コード|ID|ＩＤ)|(?:(?:社員|従業員|職員|スタッフ)の?|(?<![一-龥])担当者の?)[ 　]?(?:番号|コード|(?:[NnＮ][OoＯｏ]|[CcＣ][DdＤ])(?![A-Za-z]))|パスワード|暗証番号|(?:認証|確認)コード")
# 秘密の名前の語を含んでも、値が件数・日時・区分・利用者の番号なら漏れではない（名前の終わりの語, 値の形）
HARMLESS = [(frozenset(ws), re.compile(rx)) for ws, rx in (
    ("count cnt total length len size limit flg flag sec seconds minutes days ttl timeout in".split(), r"-?[0-9]+(?:\.[0-9]+)?$"),
    ("at timestamp".split(), r"[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}"),
    ("type kind status state result".split(), r"[^\W\d_]{1,12}$"))]
NUMBER_OF_USER = re.compile(r"(?:[0-9]{1,9}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})$")
# 値でない言葉（空・真偽・無いことを言う語）
NOT_A_VALUE = {"", "null", "none", "true", "false", "undefined", "nil", "必須", "任意", "あり", "なし", "有", "無", "空", "未入力"}
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.\-]*")
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
# 名前の後ろに来てよい、値との間の字（引用符・区切り・開く括弧・空白・行の頭の印「api-1  | 」）
BETWEEN = re.compile(r"""(?:\[\])?(?P<close>[\\"']*)[ \t]*(?P<sep>=>|:=|[:=：＝,])(?P<open>(?:[ \t\r\n\\"'\[{(]|\bb(?=["'])|\n[\w.\-]{1,40}[ \t]*\|)*)""")
VALUE = re.compile(r"""(?:[^\s"'\\,;&\]})・（]|・(?!\s|[\w.\- ]{1,60}=)|（(?!(?:新しい行|変わった行|消えた行)）(?:\n|$)))+""")   # 行の見出しの「・次の列=」と「（新しい行）」は値でない
TAIL = re.compile(re.escape(MASKED) + r"""[\\]*["'][\\"']*[A-Za-z0-9]""")
SPLIT = re.compile(r"""(?:name|key|header|field)[\\]*["']\s*:\s*[\\]*["']([\w.\- ]{1,60})[\\]*["']\s*,\s*[\\]*["']val(?:ue|ues)?[\\]*["']\s*:\s*[\\"'\[{ \t]*([^\s"'\\,}\]]*)""")   # {"name": "Cookie", "value": "…"}
KEY_HEADS = ("AKIA", "ASIA", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "sk-", "xoxb-", "xoxp-", "xoxa-", "xoxr-", "xoxs-", "eyJ")
COUNT = re.compile(r"^[0-9]{1,3}$|^[0-9]+(?:文字|桁|分|秒|日|時間|回|件|個|字)")


def _is_secret(name: str) -> bool:
    words = [w.lower() for w in WORDS.findall(name)]
    whole = re.sub(r"[^a-z]", "", name.lower())
    return bool(JAPANESE.fullmatch(name)) or whole in ALONE or whole.endswith(ENDS) or bool(SECRET_WORDS & {*words, whole}) or any(p in SECRET_PAIRS for p in zip(words, words[1:])) or any(whole == a + b or a != "emp" and whole.endswith(a + b) for a, b in SECRET_PAIRS)   # temp_id は emp_id でない


def _harmless(name: str, value: str) -> bool:
    value = urllib.parse.unquote(value)
    words = [w.lower() for w in WORDS.findall(name)]
    if words[-1:] == ["id"] and words[-2:-1] and words[-2] in ("user", "employee", "staff", "emp") or re.sub(r"[^a-z]", "", name.lower()) in ("userid", "employeeid", "staffid", "empid") \
            or re.fullmatch(r"(?:ユーザー?|利用者|社員|従業員|職員|スタッフ)の?[ 　]?(?:ID|ＩＤ)", name):
        return bool(NUMBER_OF_USER.match(value))
    return any(words[-1:] and words[-1] in ends and rx.match(value) for ends, rx in HARMLESS)


def _named(text: str) -> bool:
    """秘密の名前の次に、伏せていない値が来ているか。"""
    for m in itertools.chain(NAME.finditer(text), JAPANESE.finditer(text)):
        name = m.group(0).rstrip(".-")
        if not _is_secret(name):
            continue
        gap = BETWEEN.match(text, m.end())
        if gap is None or gap.group("sep") == "," and not gap.group("close"):   # 「,」は ('password', '…') と [[…], ["cookie", "…"]] の組だけ。文の中の読点の並びは値でない
            continue
        if gap.group("sep") == "," and not re.search(r"""(?:\(|[\[,][ \t\r\n]*\[)[ \t\r\n]*(?:[\w.\-]{1,40}[ \t]*\|[ \t]*)?b?[\\"']*$""", text[max(0, m.start() - 60):m.start()]):
            continue
        v = VALUE.match(text, gap.end())
        got = v.group(0) if v else ""
        if got.startswith(MASKED) or got.lower() in NOT_A_VALUE or COUNT.match(got) or _harmless(name, got):
            continue
        return True
    return False


def _mail(text: str) -> bool:
    for at in re.finditer(r"@|＠|%40", text):
        user, host = re.search(r"[A-Za-z0-9._%+\-]*$", text[max(0, at.start() - 64):at.start()]).group(0), re.match(r"[A-Za-z0-9.\-]*", text[at.end():at.end() + 200]).group(0).strip(".-")
        parts = host.split(".")
        if user and len(parts) > 1 and all(parts) and parts[-1].isalpha() and len(parts[-1]) > 1:
            return True
    return False


def _phone(text: str) -> bool:
    """携帯と、ハイフンで 3 つに分けた電話（市外局番から 10〜11 桁）。"""
    for m in re.finditer(r"(?<![0-9A-Za-z.\-:])0[0-9]{1,4}-[0-9]{1,4}-[0-9]{3,4}(?![0-9\-])|(?<![0-9A-Za-z])0[5789]0[0-9]{8}(?![0-9A-Za-z])", text):
        if len(re.sub(r"\D", "", m.group(0))) in (10, 11):
            return True
    return False


def _key(text: str) -> bool:
    if "PRIVATE KEY-----" in text:
        return True
    return any(w.startswith(h) and len(w) >= len(h) + 16 for h in KEY_HEADS for w in re.findall(r"(?<![A-Za-z0-9_\-])" + re.escape(h) + r"[A-Za-z0-9_\-.]*", text))


def _split(text: str) -> bool:
    return any(_is_secret(m.group(1)) and _bare(m.group(2), m.group(1)) for m in SPLIT.finditer(text))


def in_text(text: str) -> bool:
    return bool(TAIL.search(text)) or _named(text) or _split(text) or _mail(text) or _phone(text) or _key(text)


def found(v) -> bool:
    """値（文字・dict・list の中まで）に、伏せていない物が残っているか。"""
    if isinstance(v, str):
        return in_text(v)
    if isinstance(v, dict):
        said = next((v[k] for k in ("name", "key", "header", "field") if isinstance(v.get(k), str) and _is_secret(v[k])), "")
        if said and any(_bare(v.get(k), said) for k in ("value", "values", "val")):
            return True
        return any(in_text(str(k)) or _is_secret(str(k)) and _bare(x, str(k)) or found(x) for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return any(found(x) for x in v)
    return False


def _bare(v, name: str) -> bool:
    """秘密の名前の値として、伏せていない物があるか。"""
    if isinstance(v, dict):
        return any(_bare(x, name) for x in v.values())
    if isinstance(v, (list, tuple)):
        return any(_bare(x, name) for x in v)
    return isinstance(v, str) and not v.strip().startswith(MASKED) and v.strip().lower() not in NOT_A_VALUE and not _harmless(name, v.strip())
