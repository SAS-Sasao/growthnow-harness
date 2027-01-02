"""伏せる名前の揺れと、伏せ過ぎ。名前の元（語の並び）× 書き方 × 入れ物 を機械で作り、答えを先に決めて見る。

成績書は発注元に渡す。ログインに使う名前・合言葉・連絡先は残さず、件数・真偽・番号・商品や施設の名前は消さない（消すと証跡が読めない）。
"""
import itertools
import json
import urllib.parse

import pytest
import yaml

import evidence_capture as EC
import evidence_leaks as EL
import test_evidence_book as TE

VALUE = "yamada01x"   # 値の形だけでは、伏せる物と分からない値
# 語の並び。ここから書き方を作る
LOGIN = [("login", "id"), ("login", "name"), ("user", "id"), ("user", "name"), ("login", "user"), ("user", "account")]
SECRETS = [("csrf",), ("csrf", "token"), ("xsrf", "token"), ("refresh",), ("refresh", "token"), ("bearer",), ("ssn",), ("password",), ("api", "key"), ("access", "token"),
           ("session", "id"), ("client", "secret"), ("totp",), ("recovery", "code"), ("verification", "code"), ("security", "code")]
CONTACTS = [("mail",), ("email",), ("e", "mail"), ("mail", "address"), ("phone", "number"), ("mobile", "phone"), ("tel",), ("fax", "no"), ("postal", "code"), ("birth", "date"),
            ("home", "address"), ("account", "holder")]
# 社員番号。人と結び付くので、数だけの番号でも伏せる（行は「何行目」でたどれる）
STAFF = [(who, what) for who in ("employee", "staff", "emp", "shain", "tanto") for what in ("no", "number", "code", "cd")]
JAPANESE = ["社員No", "社員 No.", "社員ＮＯ", "社員CD", "従業員No", "担当者コード", "担当者番号", "担当者CD", "社員番号", "社員コード", "従業員番号", "職員番号", "社員 ID", "スタッフコード",
            "ログイン ID", "ログインID", "ログインＩＤ", "ログイン名", "ユーザー ID", "ユーザID", "ユーザー名", "利用者 ID", "利用者ID", "メール", "メールアドレス", "Ｅメール", "電話", "電話番号",
            "携帯電話", "住所", "氏名", "生年月日", "口座名義", "パスワード", "認証コード", "暗証番号"]


def spell(words: tuple[str, ...]) -> set[str]:
    cap = [w.capitalize() for w in words]
    return {"_".join(words), "-".join(words), "".join(words), "_".join(words).upper(), "-".join(cap), "".join(cap), words[0] + "".join(cap[1:]),
            words[0] + "".join(w.upper() if w == "id" else w.capitalize() for w in words[1:])}


def holders(name: str, v) -> dict[str, tuple]:
    """名前と値の入れ物（字・dict）。英字の名前は SQL・URL・見出しにも入れる。"""
    raw = v if isinstance(v, str) else json.dumps(v)
    out = {"dict": {name: v}, "入れ子": {"body": [{"data": {name: v}}]}, "詰めた JSON": json.dumps({name: v}, ensure_ascii=False, separators=(",", ":")),
           "ログの JSON": "api-1  | " + json.dumps({"level": "INFO", "req": {name: v, "n": 1}}, ensure_ascii=False), "字下げの JSON": json.dumps({"a": {name: v}}, ensure_ascii=False, indent=2),
           "Python の値": repr({name: v}), "k: v": f"{name}: {raw}", "k=v": f"x=1 {name}={raw} y=2"}
    if name.isascii():
        out |= {"URL": f"GET /api/x?{name}={urllib.parse.quote(raw)}&page=2", "SQL の条件": f"select * from t where {name} = '{raw}'",
                "INSERT": f"INSERT INTO t ({name}, n) VALUES ('{raw}', 1)", "見出しの組": {"name": name, "value": raw}}
    return out


def _left(name: str) -> list[tuple]:
    bad = []
    for kind, x in holders(name, VALUE).items():
        got = EC.scrub(x)
        if VALUE in json.dumps(got, ensure_ascii=False):
            bad.append((name, kind, "残る"))
        if EC.scrub(got) != got or EC.leaks(got):
            bad.append((name, kind, "伏せた後も鳴る"))
    return bad


@pytest.mark.parametrize("words", LOGIN + SECRETS + CONTACTS + STAFF + [("employee", "id"), ("staff", "id")], ids="_".join)
def test_伏せる名前は_書き方と入れ物によらず伏せる(words):
    names = {p + n for n in spell(words) for p in ("",)} | {f"{p}_{'_'.join(words)}" for p in ("new", "customer", "x")}
    if len(words) == 1 and words[0] in ("refresh", "bearer"):   # ほかの語が付くと別の意味になる（refresh_interval）ので、その名前だけのとき
        names = spell(words)
    assert [b for n in sorted(names) for b in _left(n)] == []


@pytest.mark.parametrize("name", JAPANESE)
def test_日本語の名前も_書き方と入れ物によらず伏せる(name):
    assert _left(name) == []


@pytest.mark.parametrize("words", [w for w in LOGIN + SECRETS if w != ("login", "user") and w != ("user", "account")] + STAFF + [("employee", "id")], ids="_".join)
def test_見つける側も_ログインの名前と秘密の名前で鳴る(words):
    """伏せる側の漏れに気づけるよう、見つける側だけで見る。"""
    quiet = [(n, kind) for n in sorted(spell(words)) for kind, x in holders(n, VALUE).items() if kind not in ("SQL の条件", "INSERT") and not EL.found(x)]
    assert quiet == []


@pytest.mark.parametrize("name", ["ログイン ID", "ログインID", "ユーザー名", "利用者 ID", "パスワード", "認証コード"])
def test_見つける側も_日本語の名前で鳴る(name):
    assert [k for k, x in holders(name, VALUE).items() if not EL.found(x)] == []


UUID = "3f2b8c1e-9d4a-4f6b-8a2c-1e5d7f9b0c3a"
# 消してはいけない物（名前, 値）。伏せる名前の語を含むが、値は人も合言葉も指さない
KEEP = [(n, v) for n in ("token_count", "address_count", "mail_count", "emailCount", "session_count", "password_length", "phone_cnt") for v in (0, 3, 120, 15000)]
KEEP += [(n, v) for n in ("email_sent", "invoice_mail_required", "password_change_required", "emailVerified", "address_changed", "phone_flg", "token_expired", "mail_enabled") for v in (True, False)]
KEEP += [("email_sent_at", "2028-02-15T10:00:00+09:00"), ("password_changed_at", "2028-02-15 10:00:00"), ("token_expires_at", "2028-02-15T10:00:00Z"), ("session_timeout_sec", 1800)]
KEEP += [("shipping_address_id", 12), ("shipping_address_id", "A000012"), ("addressId", 12), ("mail_template_id", "MT-003"), ("email_id", UUID), ("address_type", "納品先"), ("mail_status", "送信済み")]
KEEP += [("user_id", UUID), ("userId", 1024), ("user_type", "社員"), ("user_status", "利用中"), ("last_login_at", "2028-02-15T09:00:00+09:00"), ("login_count", 3), ("login_result", "成功")]
KEEP += [(n, "テスト品Ｘ") for n in ("product_name", "product_name_kana", "institution_name_kana", "item_name", "商品の名前", "商品名", "施設の名前", "部署の名前", "医療機関名", "倉庫の名前", "画面の名前")]
KEEP += [("メール送信件数", 3), ("メール送信済み", True), ("メールの状態", "送信済み"), ("電話の件数", 2), ("住所の件数", 4), ("トークンの数", 120), ("ログイン日時", "2028-02-15 10:00:00"), ("利用者区分", "社員")]
KEEP += [("employee_id", UUID), ("staffId", 1024), ("employee_count", 12), ("staff_type", "正社員"), ("approved_by", "E00001"), ("registered_by", "E00002"), ("承認者", "E00001")]
KEEP += [(n, "A00123456") for n in ("temp_id", "temp_code", "tempNo", "template_no", "attempt_no", "item_code", "plugin_id", "exempt_code")]   # emp・login を一部に含むだけの名前
KEEP += [("医療機関担当者番号", "C00000001"), ("担当者数", 3), ("社員Note", "x"), ("tanto_count", 3), ("社員区分", "正社員")]
KEEP += [("author", "SYS"), ("cancel_key", "K1"), ("institution_code", "H000000001"), ("request_id", "IT-01_P01_S02"), ("order_no", "J0000001"), ("refresh_interval", 30), ("approved_by", UUID),
         ("担当", "佐藤"), ("contact_no", "C00000001"), ("contact_status", "担当中"), ("refreshed", True), ("zip_file", "IF01_000001.csv")]


@pytest.mark.parametrize("name, value", KEEP, ids=[f"{n}={v}" for n, v in KEEP])
def test_件数と真偽と番号と_商品や施設の名前は消さない(name, value):
    cut = [(kind, got) for kind, x in holders(name, value).items() if (got := EC.scrub(x)) != x or EC.leaks(x)]
    assert cut == []


def test_伏せる名前に件数の語が付いても_値が合言葉なら伏せる():
    for name, v in itertools.product(("token_count", "password_length", "email_sent", "shipping_address_id", "session_type"), ("s3cr3tValue9x", "山田 太郎の家")):
        assert EC.scrub({name: v}) == {name: EC.MASK}, (name, v)


def test_成績書の_DB_の前後で_ログイン_ID_は伏せ_利用者の区分と番号は読める(tmp_path):
    root = TE.data_project(tmp_path)
    (root / "specs/design/sales/entities/EN-090.yaml").write_text(yaml.safe_dump({"id": "EN-090", "name": "利用者", "table": "app_user", "attributes": [
        {"name": "利用者 ID", "column": "user_id", "pk": True}, {"name": "ログイン ID", "column": "login_cd"}, {"name": "利用者区分", "column": "user_type"},
        {"name": "メール送信件数", "column": "sent"}, {"name": "ご案内の電話の可否", "column": "call_ok"}]}, allow_unicode=True), encoding="utf-8")
    ent = EC.entities(root)["app_user"]
    row = {"user_id": UUID, "login_cd": VALUE, "user_type": "社員", "sent": 3, "call_ok": True}
    got = EC.scrub_table({"table": "app_user", "before": [], "after": [row]}, ent["personal"])["after"][0]
    assert got == row | {"login_cd": EC.MASK}


def test_伏せる列の数え方は_試しの案件の列でも_消し過ぎない():
    """お試し案件にある列の名前で、業務の列を巻き込まない（名前と代表の値を写した物）。"""
    seen = {"product_name_kana": "テストヒンエックス", "institution_name_kana": "テストビョウイン", "invoice_mail_required": True, "password_change_required": False, "employee_no": "E00001", "sales_rep_no": "E00002",
            "login_result": "成功", "postal_code": "000-0000", "client_address": "192.0.2.1", "login_id": VALUE, "login_id_input": VALUE, "account_holder": "ヤマダ"}
    gone = {k for k, v in EC.scrub(seen).items() if v == EC.MASK}
    assert gone == {"postal_code", "client_address", "login_id", "login_id_input", "account_holder", "employee_no"}


@pytest.mark.parametrize("value", ["10234", 10234, "E00001", UUID])
def test_社員番号は_値の形によらず伏せる(value):
    assert EC.scrub({"employee_no": value, "社員番号": value}) == {"employee_no": EC.MASK, "社員番号": EC.MASK}


def test_社員番号を指す列は_名前が違っても伏せ_承認者の列は残す(tmp_path):
    root = TE.data_project(tmp_path)
    (root / "specs/design/sales/entities/EN-091.yaml").write_text(yaml.safe_dump({"id": "EN-091", "name": "商談", "table": "deal", "attributes": [
        {"name": "商談番号", "column": "deal_no", "pk": True}, {"name": "担当営業", "column": "sales_rep_no", "fk": "EN-001.employee_no"},
        {"name": "承認者", "column": "approved_by", "fk": "EN-004.user_id"}]}, allow_unicode=True), encoding="utf-8")
    row = {"deal_no": "D0001", "sales_rep_no": "E00002", "approved_by": "E00001"}
    got = EC.scrub_table({"table": "deal", "before": [], "after": [row]}, EC.entities(root)["deal"]["personal"])["after"][0]
    assert got == row | {"sales_rep_no": EC.MASK}
