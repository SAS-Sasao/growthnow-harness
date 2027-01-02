"""evidence_capture — E2E の手順ごとに、画面・アプリのログ・DB の前後を道具が取り、結果の記録（results.jsonl）に結ぶ（backlog 350）。

決め: 要る所のログと DB の記録も道具が取り、人の手の貼り付けをなくす。
撮り方の約束: .claude/skills/build-loop/references/evidence.md。成績書（Excel）にするのは tools/evidence_book.py。

E2E（pytest + Playwright）からの使い方:

    rec = Recorder(root, root / "out/evidence" / run_name, run_meta)
    with rec.step("IT-01", "P1", 2, page=page, db=[{"table": "order_header", "where": "order_no = 'J00000001'"}]) as rid:
        page.set_extra_http_headers({"X-Request-ID": rid})   # api のログをこの ID で絞る
        page.get_by_role("button", name="受注を登録").click()
    rec.expect("IT-01", "P1", 1, actual="…", result="OK", page=page)

- 画面: 手順の後に page.screenshot（1280×800・全頁でなく画面の範囲・動きを止める・カーソルを隠す）
- ログ: 手順の始まりから終わりまでの api のログ（docker compose logs --since --until）。要求の ID（X-Request-ID）を含む行に絞る。
  要求の ID を持たない処理（バッチ）は request_id=None で時刻の範囲だけで絞る
- DB: 手順の前と後に、表ごとに SELECT（docker compose exec の psql。読むだけの取引）。個人の情報らしい列は書く前に伏せる
- 取る物（どの手順でどの表を取るか）は結合テスト仕様の原本の evidence の欄から決める（evidence_book.capture_plan）
- 操作マニュアルに載せる手順は screen（画面の番号）と mark（印を付ける所）を渡す。操作の前の写し（…_before.png）と、印の場所を記録に残す。
  写しには印を描かない（描くのは文書を作る tools/render_slides.py）
- 撮った画面に試験用の字（TEST_WORDS と、案件の user-manual.yaml の shot_ng_words）があれば、字の種類だけを test_words に記録する（画面の文は残さない）。
  説明書の写しは説明書向けのデータで撮り、out/manual-shots/<回>/ に説明書の番号（UM-01）で記録する（tools/manual_shots.py）
"""
from __future__ import annotations

import ast
import contextlib
import datetime as dt
import functools
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata
import urllib.parse
from typing import Callable, Iterator

import evidence_leaks as EL
import id_shapes as ID
import level_cover as LC
import source_yaml as yaml

MASK = "＊伏せ＊"
# 伏せる名前（列・JSON のキー・k=v の k）。キャメルケースは _ でつないだ形にしてから見る。業務の名前（商品名・医療機関名・受注番号・金額）は伏せない
PII_RE = re.compile(r"mail|(?<!ho)(?<!in)tel(?!emetry|l)|phone|fax|mobile|address|addr|birth|kana|person_name|employee_name|contact_name|user_name|login_name|my_number|postal|zip|"
                    r"(?<![a-z])(ju+sho|denwa|keitai|yu+bin|seinengappi|s(h)?imei)|氏名|名前|フリガナ|ふりがな|電話|携帯|メール|住所|郵便番号|生年月日|誕生日|口座番号|カード番号|マイナンバー|"
                    r"account_?holder|口座名義|(顧客|患者|担当者?|利用者|社員|従業員|会員|申請者|承認者|連絡先|受取人|代表者)(の)?(氏)?名", re.I)
SECRET_RE = re.compile(r"passw|pwd|pass_?phrase|secret|token|credential|(api|access|private|encryption|signing|account|auth|shared|master)[_ -]?key|sess(ion|_?id)|jwt|cookie|authorization|signature|"
                       r"パスワード|暗証番号|トークン|認証キー|秘密|(?:^|_)[cx]srf|(?:^|_)(?:ssn|totp)(?:_|$)|(?:recovery|verification|security|one_?time|auth|backup)_?code|(?:認証|確認)コード|^(?:refresh|bearer)$", re.I)
# 名前の全体か、_ で区切った語が当たるときだけ伏せる物（短い語。shipping の中の pin などを巻き込まない）
WORD_RE = re.compile(r"^(names?|name_(kanji|kana|first|last)|shimei|contact|cell)$|(^|_)(pin|otp|cvv|cvc)(_|$)|(^|[_.])(sid|sig)$|(^|_)(card|account|insurance|insured|my|passport)_?(no|num|number)$", re.I)
# 人名らしい _name の列（業務の名前 product_name・institution_name 等は伏せない。レビューの指摘 10）
PERSON_NAME_RE = re.compile(r"(^|_)(last|first|full|family|given|middle|customer|patient|doctor|staff|contact|person|user|employee|member|"
                            r"owner|recipient|sender|applicant|approver|requester|guardian|representative|"
                            r"tanto(sha)?|kokyaku|kanja|riyo(u)?sha|shain|ju(u)?gyo(u)?in|kaiin|shinsei(sha)?|sho(u)?nin(sha)?|daihyo(u)?(sha)?|renrakusaki|uketorinin)_?(name|nm|mei)$", re.I)
# ログインに使う名前。利用者 ID（user_id）は、値が機械の付けた番号（数・UUID）なら人を指さないので残す（行をたどれなくなる）
LOGIN_RE = re.compile(r"(^|_)(log_?in|sign_?in)_?(id|user|account|name|cd)(_|$)|(ログイン|サインイン)の?[ _]?(ID|名|アカウント)", re.I)
USER_RE = re.compile(r"(^|_)user_?(id|account|cd)(_|$)|^user$|(^|_)(employee|staff|emp)_?id(_|$)|(ユーザー?|利用者)の?[ _]?(ID|名|アカウント)|(社員|従業員|職員|スタッフ)の?[ _]?ID", re.I)
# 社員番号。人と結び付くので、数だけの番号でも伏せる（承認者などの列 approved_by は、業務の記録として残す）
STAFF_RE = re.compile(r"(^|_)(employee|staff|emp|shain|tanto)_?(no|num|number|code|cd)(_|$)|((社員|従業員|職員|スタッフ)の?|(?<![一-龥])担当者の?)[ _]?(番号|コード|(No|CD)(?![a-z]))", re.I)
# 商品・施設・画面などの名前。人の名前ではないので、読みがなが付いても伏せない
THING_RE = re.compile(r"(^|_)(product|item|goods|material|institution|hospital|clinic|facility|department|section|office|branch|warehouse|center|maker|manufacturer|supplier|category|company|shop|store|bank|"
                      r"file|table|column|screen|report|job|system|role)_?name(_?(kana|kanji))?(?=_|$)|^zip_?file|"
                      r"(商品|品目|製品|施設|医療機関|病院|会社|企業|部署|部門|営業所|拠点|倉庫|センター|画面|帳票|ファイル|表|列|項目|機能|役割)の?名(前|称)?の?(カナ|フリガナ|ふりがな)?", re.I)
# 伏せる語を含んでも、値が件数・真偽・日時・区分・番号なら残す名前の終わり（値の形も PLAIN で見る。合言葉の入った token_count は伏せる）
_NUM = r"^-?[0-9]+(\.[0-9]+)?$"
_WORD = r"^[^\W\d_]{1,12}$"
PLAIN = [(re.compile(rx, re.I), re.compile(val, re.I)) for rx, val in (
    (r"_(count|cnt|total|length|len|size|limit|flg|flag|sec|seconds|minutes|days|ttl|timeout|expires_in)$|(件数|回数|個数|の数|文字数|桁数)$", _NUM),
    (r"_(at|timestamp)$|日時$|期限$", r"^[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}([T ][0-9:.]+(Z|[+-][0-9:]+)?)?$"),
    (r"_(type|kind|status|state|result)$|(状態|区分|種別|結果|要否|有無|可否|済み?|フラグ)$", _WORD),
)]
ID_NAME_RE = re.compile(r"(mail|address|addr|phone|tel)(_[a-z]+)?_id$", re.I)
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$")
BAD_WHERE_RE = re.compile(r";|--|/\*|\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|do)\b", re.I)
ROW_LIMIT = 200   # 条件（where）のある表で取る行の上限。超えたら切り捨てを記録し、check の誤りにする（条件を絞り直す）
NEWEST = 20       # 条件の無い表（既定の取り方）で取る、主キーの新しい順の行の数。古い行の変化は見えないので check で知らせる
RUN_KEYS = ("spec_tag", "commit", "executor", "started")   # 回の頭に必ず要る欄（どれかが欠けた回の記録は OK にしない）
SPEC_TAG_RE, COMMIT_RE = re.compile(r"^spec/v\d+(\.\d+)*$"), re.compile(r"^[0-9a-f]{7,40}$")   # 版は決まった形の値だけ（「最新」「unknown」では、どの版か分からない）
REAL, MOCK = LC.REAL, LC.MOCK   # 外部結合の相手（回の頭の with）。値は原本の回した記録 ran の with と同じ物（level_cover が持つ）
MODES = {"partner": REAL, "mock": MOCK}   # 環境変数 EXTERNAL_IF_MODE の値 → 相手
SHOT = {"full_page": False, "animations": "disabled", "caret": "hide"}
SCREEN_LIST = "docs/02-design/02-screens/screens.yaml"
SCREEN_DETAIL = "specs/design/*/screens/{}.yaml"
SHOWN = ("pattern", "slots", "layout", "actions", "search", "list", "fields", "messages")   # 画面詳細のうち、画面に出る物（根拠・目的・更新の日では古くしない）
UNSEEN = ("meta", "note", "notes", "decided_by", "inquiry", "pending")   # 画面の定義のうち、画面に出ない欄（直しても写しは古くならない）
MANUAL = "docs/03-operations/user-manual.yaml"   # 案件が足す試験用の字は shot_ng_words
# 操作マニュアルに載せる写しに出てはいけない試験用の字 (呼び名, 形)。説明書の写しは、説明書向けのデータで撮る
TEST_WORDS = (("e2e", r"(?<![0-9a-z])e2e(?![0-9a-z])"), (".invalid", r"\.invalid(?![\w-])"), (".test", r"@[\w.\-]+\.test(?![\w-])"),
              ("架空", "架空"), ("ダミー", "ダミー"), ("開発用", "開発用"), ("試験用", "試験用"), ("テスト用", "テスト用"), ("部品の見本", "部品の見本"))
# 写しに見えている字（本文と、入力欄に入っている値か案内の字）。パスワードの欄は読まない
WORDS_JS = """() => {
  const seen = e => e.getClientRects().length > 0;
  const fields = Array.from(document.querySelectorAll('input:not([type=password]):not([type=hidden]), textarea, select')).filter(seen)
    .map(e => e.tagName === 'SELECT' ? Array.from(e.selectedOptions, o => o.text).join(' ') : (e.value || e.placeholder || ''));
  return [document.body.innerText, ...fields].join('\\n');
}"""


def _run(args: list[str]) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")   # 秒の下まで（ログの範囲を秒で切り捨てない。レビューの指摘 9）


def _plus_second(t: str) -> str:
    """docker compose logs --until は、その時刻の前までを返す。終わりの秒の中のログを落とさないよう 1 秒足す。"""
    try:
        return (dt.datetime.fromisoformat(t) + dt.timedelta(seconds=1)).isoformat(timespec="seconds" if "." not in t else "milliseconds")
    except ValueError:
        return t


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- 記録の控え（OK は「今の仕様の文・同じ版・同じ回」の記録だけから出す）
def _digest(v) -> str:
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def run_sha(meta: dict) -> str:
    """回の頭（版・実施者・始めた時刻・外部結合の相手）の控え。フォルダを使い回す・回の頭だけを差し替えると、記録の行の控えと合わなくなる。"""
    return _digest([str(meta.get(k) or "") for k in RUN_KEYS + ("with",)])


def spec_sha(item: dict, pattern: dict) -> str:
    """実施したときの仕様の文（前提・入力・手順・期待値）の控え。後で仕様を直したら合わなくなり、前の記録の OK を使わない。"""
    return _digest([pattern.get("precondition") or item.get("precondition")] + [pattern.get(k) for k in ("input", "steps", "expected")])


def spec_pattern(root: pathlib.Path, it: str, pattern: str) -> tuple[dict, dict] | None:
    """結合テストの原本の (シナリオ, パターン)。無ければ None。"""
    for lv, src in LC.SOURCE.items():
        p = root / "docs/02-design/06-tests" / src
        if not lv.endswith("結合") or not p.is_file():
            continue
        y = yaml.safe_load(p.read_text(encoding="utf-8"))
        items = y.get("items") if isinstance(y, dict) else None
        for x in items if isinstance(items, list) else []:
            if isinstance(x, dict) and str(x.get("id")) == it:
                for pt in x["patterns"] if isinstance(x.get("patterns"), list) else []:
                    if isinstance(pt, dict) and str(pt.get("id")) == pattern:
                        return x, pt
    return None


def _shown(v):
    if isinstance(v, dict):
        return {k: _shown(x) for k, x in v.items() if k not in UNSEEN}
    return [_shown(x) for x in v] if isinstance(v, list) else v


def screen_sha(root: pathlib.Path, screen: str) -> str:
    """画面の定義（画面一覧の名前と、画面詳細の原本）の控え。撮った後に画面の定義が変われば合わなくなる。定義の無い番号は空。"""
    if not re.fullmatch(ID.of("SC"), screen or ""):
        return ""
    p = root / SCREEN_LIST
    y = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
    item = next((x for x in (y.get("items") if isinstance(y, dict) else None) or [] if isinstance(x, dict) and str(x.get("id")) == screen), None)
    found = [yaml.safe_load(f.read_text(encoding="utf-8")) for f in sorted(root.glob(SCREEN_DETAIL.format(screen)))]
    details = [{k: _shown(v) for k, v in y.items() if k in SHOWN} for y in found if isinstance(y, dict)]
    if item is None and not details:
        return ""
    return _digest([str((item or {}).get("name") or ""), details])


def _png_size(path: pathlib.Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def _marks(mark) -> list[tuple[str, object]]:
    """mark（locator 1 つ・一覧・{名前: locator}）→ [(名前, locator)]。名前の無い物は 1 からの番号。"""
    if mark is None:
        return []
    if isinstance(mark, dict):
        return [(str(k), v) for k, v in mark.items()]
    return [(str(n), v) for n, v in enumerate(mark if isinstance(mark, (list, tuple)) else [mark], 1)]


# 印を付ける部品の名前（ボタンや欄の字）と種類と、見えているかと、同じ名前・種類の部品が幾つ見えているか。表の行の字はデータなので控えない
PART_JS = r"""e => {
  const t = s => (s || "").replace(/\s+/g, " ").trim();
  const root = e.getRootNode();
  const words = n => {
    if (!n) return "";
    const c = n.cloneNode(true);
    c.querySelectorAll("input,select,textarea,option,kbd,svg,script,style").forEach(x => x.remove());
    return t(c.textContent);
  };
  const kindOf = x => {
    const tag = x.tagName.toLowerCase(), type = (x.getAttribute("type") || "").toLowerCase(), role = x.getAttribute("role") || "";
    if (["checkbox", "radio"].includes(type) || ["checkbox", "radio", "switch"].includes(role)) return "check";
    if (["button", "a", "summary"].includes(tag) || ["button", "submit", "reset", "image"].includes(type) || ["button", "link", "tab", "menuitem"].includes(role)) return "press";
    if (tag === "select" || ["combobox", "listbox"].includes(role)) return "choose";
    if (tag === "input" || tag === "textarea" || x.isContentEditable) return "type";
    if (tag === "tr" || role === "row") return "row";
    return x.querySelector("input[type=checkbox],input[type=radio]") ? "group" : "other";
  };
  const nameOf = (x, kind) => {
    if (["row", "group", "other"].includes(kind)) return "";
    const by = (x.getAttribute("aria-labelledby") || "").split(" ").filter(Boolean).map(i => words(root.getElementById(i))).join(" ");
    let name = t(x.getAttribute("aria-label")) || t(by);
    if (!name && x.labels && x.labels.length) name = words(x.labels[0]);
    if (!name && kind === "press") name = x.tagName === "INPUT" ? t(x.value || x.alt) : words(x) || t(x.title);
    if (!name && kind !== "press") name = t(x.placeholder || x.title);
    return name;
  };
  const kind = kindOf(e), name = nameOf(e, kind);
  const key = s => s.replace(/必須|任意|[\s*＊()（）]/g, "");
  const shown = x => x.getClientRects().length > 0 && getComputedStyle(x).visibility !== "hidden";
  const same = !name ? 1 : 1 + Array.from(root.querySelectorAll("button,a,summary,input,select,textarea,[role],[contenteditable]"))
    .filter(x => x !== e && !e.contains(x) && !x.contains(e) && shown(x) && kindOf(x) === kind && key(nameOf(x, kind)) === key(name)).length;
  const r = e.getBoundingClientRect(), hit = root.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  const seen = !!hit && (hit === e || e.contains(hit) || Array.from(e.labels || []).some(l => l.contains(hit)));
  return { name: name, kind: kind, hidden: !seen, same: same };
}"""


def step_sha(do) -> str:
    """手順の文（すること）の指紋。撮った後に文が変われば合わなくなる。字の間の空きは見ない。"""
    text = "".join(map(str, do)) if isinstance(do, list) else str(do or "")
    return _digest(re.sub(r"\s+", "", text))


def external_ids(root: pathlib.Path) -> set[str]:
    """外部結合のシナリオの ID（段を決めるのは level_cover.scenario_levels だけ）。"""
    docs = [yaml.safe_load(p.read_text(encoding="utf-8")) if (p := root / "docs/02-design/06-tests" / LC.SOURCE[lv]).is_file() else None for lv in ("内部結合", "外部結合")]
    return {str(x.get("id")) for x in LC.scenario_levels(*docs)["外部結合"]}


def started_at(meta: dict) -> dt.datetime | None:
    """回の始めの時刻。時差（+09:00）の無い・読めない値は None（回の後先を決められない）。"""
    try:
        t = dt.datetime.fromisoformat(str(meta.get("started") or ""))
    except ValueError:
        return None
    return t if t.tzinfo else None


def head_shape(meta: dict) -> list[str]:
    """回の頭の版が、決まった形の値か。違えば文の一覧（欄が無いのは RUN_KEYS の検査が言う）。"""
    return [f"{k}（{meta[k]}）が{want}でない" for k, rx, want in (("spec_tag", SPEC_TAG_RE, "凍結した仕様のタグ spec/vN"), ("commit", COMMIT_RE, " Git の番号（16 進の 7〜40 字）"))
            if meta.get(k) and not rx.match(str(meta[k]))]


def _head_check(meta: dict) -> None:
    lack = [k for k in RUN_KEYS if not meta.get(k)]
    if lack:
        raise ValueError(f"回の頭に {'・'.join(lack)} が無い（版・実施者・時刻の分からない記録は成績書で OK にならない）")
    if started_at(meta) is None:
        raise ValueError(f"回の頭の started は時差の付いた ISO 8601 で書く（例 2028-02-15T10:00:00+09:00）: {meta['started']!r}")
    if odd := head_shape(meta):
        raise ValueError(f"回の頭の {'・'.join(odd)}（どの版で確かめたか分からない記録は成績書で OK にならない）")


def unit_shas(root: pathlib.Path) -> dict[str, str]:
    """単体テストの仕様のケースごとの控え {UT: 文の控え}。同じ番号が 2 つあれば空の文字（どちらの結果か分からない）。"""
    out: dict[str, str] = {}
    for p in sorted((root / "specs/unit").rglob("*.yaml")) if (root / "specs/unit").is_dir() else []:
        for ut in (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("items") or []:
            if isinstance(ut, dict) and ut.get("id"):
                # 題（name）は確かめる中身ではないので控えに入れない（題の直しで、実施済みを「仕様が変わった」にしない）
                out[str(ut["id"])] = "" if str(ut["id"]) in out else _digest({k: v for k, v in ut.items() if k != "name"})
    return out


# 未追加のファイルのうち、テストの結果に関わらないと言える物: 根の直下と文書の置き場にある、人が読む文書・画像・編集の残り。
# テストやコードがデータとして読み得る種類（.txt・表計算・圧縮・.svg など）と、置き場所がここに無い物は数える（分からない物は、直しがある側にする）
ASIDE_DIRS = ("docs", "deliverables")
ASIDE_SUFFIXES = (".md", ".pdf", ".log", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".bak", ".swp", ".tmp", ".orig", ".rej")


def _aside(rel: str) -> bool:
    p = pathlib.PurePosixPath(rel)
    return (len(p.parts) == 1 or p.parts[0] in ASIDE_DIRS) and p.suffix.lower() in ASIDE_SUFFIXES


def worktree(root: pathlib.Path) -> tuple[list[str], list[str]]:
    """(コミットしていない直しのあるファイル, 直しに数えなかった未追加のファイル)。名前は案件の根からの相対。
    直しは、Git に入れたファイルの直しの全部と、未追加の物は _aside でない物。数えなかった物は、読むテストがあるかもしれないので名前を出す。
    実行の記録 out/ と、集計などの管理の記録 docs/00-project/ は数えない。Git でない所は分からないので空。"""
    def git(*args: str) -> str | None:
        try:
            r = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
        except OSError:
            return None
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None

    prefix = git("rev-parse", "--show-prefix")   # status の名前はリポジトリの頭からなので、案件の根からに直す
    out = git("status", "--porcelain", "-z", "--untracked-files=all", "--", ".", ":(exclude)out", ":(exclude)docs/00-project")
    if prefix is None or out is None:
        return [], []
    got, aside, rows = [], [], iter(out.split("\0"))
    for row in rows:
        if not row:
            continue
        state, rel = row[:2], row[3:].removeprefix(prefix.rstrip("\n"))
        if "R" in state or "C" in state:
            next(rows, None)   # 名前を変えた行の、前の名前
        (aside if state == "??" and _aside(rel) else got).append(rel)
    return got, aside


def unsaved_files(root: pathlib.Path) -> list[str]:
    return worktree(root)[0]


def dirty(root: pathlib.Path) -> bool:
    return bool(unsaved_files(root))


def unit_head(root: pathlib.Path, meta: dict) -> pathlib.Path:
    """単体テストの回の頭 out/evidence/unit/run.json を、pytest を回す直前に書く（今の仕様のケースの控えを入れる）。"""
    _head_check(meta)
    d = root / "out/evidence/unit"
    d.mkdir(parents=True, exist_ok=True)
    left, aside = worktree(root)
    put_json(d / "run.json", {**meta, "units": unit_shas(root), **({"dirty": True, "dirty_files": left} if left else {}), **({"aside_files": aside} if aside else {})})
    return d / "run.json"


HOME_RE = re.compile(r"(?<![\w./])/(?:home|Users|root|tmp|mnt|var|opt|private|workspaces?|builds?)(?:/[^\s/:,;\"'()<>]+)*/([^\s/:,;\"'()<>]+)|(?<![\w])[A-Za-z]:\\(?:[^\s\\:*?\"<>|]+\\)*([^\s\\:*?\"<>|]+)")


def no_paths(text: str) -> str:
    """手元の PC のパス（利用者のフォルダ・一時フォルダ・C:\\…）を、ファイルの名前だけにする（冊は発注元が読む。どのファイルかは残す）。"""
    return HOME_RE.sub(lambda m: m.group(1) or m.group(2), text)


def short(text: str, most: int = 300) -> str:
    """例外の文を記録に入れる形。伏せてから切る（切ってから伏せると、切れ目で形の壊れた値が残る）。伏せ字の途中では切らない。"""
    text = no_paths(scrub(text))
    if len(text) <= most:
        return text
    cut = next((most - k for k in range(len(MASK) - 1, 0, -1) if text[most - k:].startswith(MASK)), most)
    return text[:cut]


def stop_mark(e: BaseException) -> dict:
    """手順を止めた例外の印。NG（error）は Exception と pytest の Failed（pytest.fail）だけ。
    KeyboardInterrupt・SystemExit などは中断（aborted）、pytest.skip・pytest.xfail は飛ばし（skipped）で、どちらも判定は未実施
    （最後の見直し F1。飛ばした試験や Ctrl-C で止めた回を不合格と出さない）。"""
    first = str(e).strip().splitlines()[0] if str(e).strip() else ""
    text = short(f"{type(e).__name__}: {first}")
    names = {c.__name__ for c in type(e).__mro__}   # pytest の例外は __module__ が builtins に見えるので、祖先の名前で見る
    pytest_outcome = "OutcomeException" in names
    if pytest_outcome and names & {"Skipped", "XFailed"}:   # XFailed は Failed の子なので先に見る
        return {"skipped": text}
    if isinstance(e, Exception) or (pytest_outcome and "Failed" in names):
        return {"error": text}
    return {"aborted": text}


# ---------------------------------------------------------------- 伏せる（ファイルと Excel に書く値は、必ず scrub を通す）
def is_personal(col: str, personal: list[str] | tuple = ()) -> bool:
    """伏せる名前か（個人の情報・認証の情報らしい列・キー）。personal はエンティティ定義で personal: true の列。値も見るのは hides。"""
    return str(col) in (personal or ()) or bool(_kind(str(col)))


def _snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", unicodedata.normalize("NFKC", name)).replace("-", "_").replace(" ", "_")


@functools.lru_cache(maxsize=8192)
def _kind(name: str) -> str:
    """伏せる名前の種類: secret（合言葉・鍵）・login（ログインの名前）・user（利用者 ID）・pii（個人の情報）。伏せない名前は空。"""
    s = _snake(name)
    if SECRET_RE.search(s):
        return "secret"
    if LOGIN_RE.search(s):
        return "login"
    if USER_RE.search(s):
        return "user"
    s = THING_RE.sub("", s)
    return "pii" if any(rx.search(s) for rx in (PII_RE, WORD_RE, PERSON_NAME_RE, STAFF_RE)) else ""


def hides(name, v, personal: list[str] | tuple = ()) -> bool:
    """この名前のこの値を伏せるか。名前だけで決めると、件数・真偽・番号まで消えて証跡が読めない。"""
    name = str(name)
    if name in (personal or ()):
        return True
    kind = _kind(name)
    if not kind or isinstance(v, bool):
        return False
    if isinstance(v, (dict, list, tuple)):
        return kind != "user"   # {"user": {…}} は、中の名前ごとに見る
    text, snake = urllib.parse.unquote(str(v)).strip("\\\"' "), _snake(name)
    if text.lower() in ("true", "false"):
        return False
    if kind == "user" and ID.MACHINE_VALUE.match(text):
        return False
    if kind == "pii" and ID_NAME_RE.search(snake) and ID.CODE_VALUE.match(text):
        return False
    return not any(rx.search(snake) and val.match(text) for rx, val in PLAIN)


ANSI_RE = re.compile(r"(?:\x1b|#x1B)\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b\n]*(?:\x07|\x1b\\)|\x1b[@-Z\\^_]")   # 端末の色など。#x1B は pytest が junit.xml に書く形
CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
BAD_CHAR_RE = re.compile("[\ud800-\udfff\ufffe\uffff]")   # 対になっていないサロゲートなど（ファイルにも Excel にも書けない）


def clean(text: str) -> str:
    """端末の色の並びを取り、残る制御文字を見える字（␀ など）に置き換える（1 字あるだけで Excel の全部が作れなくなる）。"""
    text = ANSI_RE.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    return BAD_CHAR_RE.sub("\ufffd", CTRL_RE.sub(lambda m: chr(0x2400 + ord(m.group(0))), text))


_D, _H = "[0-9０-９]", "[-－‐‑–−]"
# 値の形で分かる物（名前が付いていなくても伏せる）。(形, 置き換え)
SHAPES = [(re.compile(rx, re.I), to) for rx, to in (
    (r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----.*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|\Z)", MASK),
    (r"(\b(?:proxy-)?authorization|\b(?:set-)?cookie)([\"']?[ \t]*[:=][ \t]*)(?![ \t\"'\\{\[])(?:=\"[^\"\n]*\"|='[^'\n]*'|[^\n\"'])+", r"\1\2" + MASK),   # HTTP の見出しは行の終わりまで
    (r"([?&]code=)[^&\s\"'<>]+(?=[^\s\"'<>]*&state=)|(?<=[?&])(state=[^&\s\"'<>]*&(?:[^\s\"'<>]*&)?code=)[^&\s\"'<>]+", lambda m: (m.group(1) or m.group(2)) + MASK),   # OAuth の戻り（業務の code=… は伏せない）
    (r"(?<![\w-])(--?(?:password|passwd|pass|token|secret|api-key)[ =])(?![-\"'])(?!＊伏せ＊)\S+", r"\1" + MASK),   # コマンドの引数
    (r"%7B(?:%22|%27)[^\s&\"'<>]+", lambda m: _encoded(m.group(0))),   # URL に入れた JSON
    (r"\b(bearer)[ \t]+(?!＊伏せ＊)[A-Za-z0-9._~+/=-]{6,}", r"\1 " + MASK),
    (r"\b(basic|digest|token)[ \t]+(?=[A-Za-z._~+/=-]{0,200}[0-9=])[A-Za-z0-9._~+/=-]{8,}", r"\1 " + MASK),
    (r"\beyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]*)?", MASK),   # JWT
    (r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|\bsk-[A-Za-z0-9_-]{16,}|\bxox[abprs]-[A-Za-z0-9-]{10,}", MASK),
    (r"(\b[a-z][a-z0-9+.-]{0,30}://)(?!＊伏せ＊@)[^\s/\"'<>]{0,200}@", r"\1" + MASK + "@"),   # 接続文字列の 利用者:パスワード@
    (r"[A-Za-z0-9._%+-]{1,64}(?:@|＠|%40)[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}", MASK),
    (rf"\+81[ \t-]?(?:\(0\))?{_D}{{1,4}}[ \t-]?{_D}{{1,4}}[ \t-]?{_D}{{3,4}}(?!{_D})", MASK),
    (rf"(?<![0-9０-９.T-])(?<![0-9]:)[0０]{_D}{{1,4}}{_H}{_D}{{1,4}}{_H}{_D}{{3,4}}(?!{_D})", MASK),
    (rf"(?<![0-9A-Za-z０-９.-])(?<![0-9]:)(?:\([0０]{_D}{{1,4}}\)[ ]?{_D}{{1,4}}{_H}?{_D}{{3,4}}|[0０]{_D}{{1,4}}[(（]{_D}{{1,4}}[)）]{_D}{{3,4}})(?!{_D})", MASK),
    (r"(?<![0-9A-Za-z.-])(?<![0-9]:)(?:0[5789]0 [0-9]{4} [0-9]{4}|0[1-9][0-9]{0,3} [0-9]{2,4} [0-9]{4})(?![0-9])", MASK),
    (rf"(?<![0-9A-Za-z０-９])[0０][5789５７８９][0０]{_D}{{8}}(?![0-9A-Za-z０-９])", MASK),   # 携帯（区切りなし）。固定電話の 10 桁は番号と見分けが付かないので、名前で伏せる
    (r"(?<![0-9A-Za-z-])[0-9]{4}([- ])[0-9]{4}\1[0-9]{4}\1[0-9]{4}(?![0-9A-Za-z-])", MASK),   # カードの番号
)]
SHAPES[0] = (re.compile(SHAPES[0][0].pattern, re.S), MASK)
# 名前と値の組（JSON・k=v・URL の問合せ・見出し・YAML）。名前が伏せる物なら値を伏せ、違えば値の中をもう一度見る（入れ子の JSON）
_KEY = r"((?:(?:api|access|private|secret|pass|credit|session|(?:ログイン|サインイン|ユーザー?|利用者|社員|従業員|職員|スタッフ|担当者)の?)[ 　])?[\w.\-]{1,60}(?:\[\])?\\*[\"']?)"
PAIR_RE = re.compile(_KEY + r"([ \t]*(?:=>|:=|[:=：＝])[ \t]*)", re.I)
VALUE_RE = re.compile(r"(?:\\+\"(?:(?!\\+\").)*(?:\\+\"|$)|\"(?:\\.|[^\"\\\n])*(?:\"|$)|'(?:''|\\.|[^'\\\n])*(?:'|$)|\[[^\]\n]*\]?|\{[^{}\n]*\}?|(?:[^\s,;&\"'}\])、。・（]|（(?!(?:新しい行|変わった行|消えた行)）(?:\n|$))|・(?!\s|[\w.\-]{1,60}[=:]|(?:[\w.\-]{1,30} )?[\w.\-]{1,30}=))+)", re.I | re.M)
SQL_RE = re.compile(r"([\w.]{1,60})([ \t]+(?:not[ \t]+)?(?:i?like|in|~~?\*?|<>|!=)[ \t]*)(\((?:'(?:[^'\n]|'')*'|[^)'\n])*\)|'(?:[^'\n]|'')*')", re.I)
MORE_RE = re.compile(r"(?:[ 　](?![\w.\-]{1,60}[ \t]*[=:])[^\s,;&\"'}\])、。]+){1,3}")   # 氏名・住所の、空白の後の続き
DONE_RE = re.compile(r"^[\\\"']*＊伏せ＊(（[^）]{0,12}）?)?[\\\"']*$")
NOT_VALUE_RE = re.compile(r"^(必須|任意|あり|なし|有|無|空|未入力|null|none|true|false|undefined)$|^[0-9]+(文字|桁|分|秒|日|時間|回|件|個|字).*$", re.I)


def _encoded(text: str) -> str:
    raw = urllib.parse.unquote(text)
    return text if scrub(raw) == raw else MASK


def _close(text: str, at: int, most: int = 20000) -> int:
    """at の括弧に対になる、閉じ括弧の次の位置。引用符の中の括弧は数えない。無ければ -1。"""
    stack, quote, i, end = [], "", at, min(len(text), at + most)
    while i < end:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if quote:
            quote = "" if c == quote or c == "\n" else quote
        elif c == '"' or c == "'" and text[i - 1:i] in tuple("[{(,: b"):
            quote = c
        elif c in "[{(":
            stack.append({"[": "]", "{": "}", "(": ")"}[c])
        elif c in "]})":
            if c != stack.pop():
                return -1
            if not stack:
                return i + 1
        i += 1
    return -1


MORE_LINE_RE = re.compile(r"""\n(?:[\w.\-]{1,40}[ \t]*\|)?(?=[ \t\]}"'])[^\n]*""")   # 閉じていない括弧の続きの行（字下げ・引用符・閉じ括弧で始まる行。ログの行の頭の「api-1  | 」は飛ばす）
OPEN_RE = re.compile(r"[\[{(]")
RAW_NUM = "\ue000"   # JSON の小数は、書いてある桁のまま戻す（9000.00 を 9000.0 にしない）


def _read(text: str, at: int) -> tuple[object, int, Callable[[object], str]] | None:
    """at の括弧から始まる JSON か Python の値を読む。(値, 終わりの次の位置, 書き戻す関数)。読めなければ None。"""
    if text[at] != "(":
        try:
            v, end = JSON_IN.raw_decode(text, at)
        except (ValueError, RecursionError):
            pass
        else:
            raw = text[at:end]
            step = re.match(r"[\[{][ \t]*\n([ \t]*)", raw)
            form = {"indent": len(step.group(1))} if step else {"separators": (", " if re.search(r",[ ]", raw) else ",", ": " if re.search(r'"[ ]*:[ ]', raw) else ":")}
            return v, end, lambda x: re.sub(f'"{RAW_NUM}([^"]*)"', r"\1", json.dumps(x, ensure_ascii=False, **form))
    line = text.find("\n", at)
    if "'" not in text[at:line if line >= 0 else None] or (end := _close(text, at, 5000)) < 0 or "'" not in text[at:end]:
        return None
    try:
        return ast.literal_eval(text[at:end]), end, repr
    except (ValueError, SyntaxError, TypeError, RecursionError):
        return None


JSON_IN = json.JSONDecoder(parse_float=lambda s: RAW_NUM + s, strict=False)


def _structs(text: str) -> str:
    """文の中の JSON（字下げ・入れ子も）と Python の値は、読んで、名前と値の組として伏せる（字面の置き換えは、書き方が変わると外れる）。"""
    out, at = [], 0
    while m := OPEN_RE.search(text, at):
        got = _read(text, m.start())
        if got is None:
            out.append(text[at:m.end()])
            at = m.end()
            continue
        v, end, back = got
        hidden = scrub(v)
        out += [text[at:m.start()], text[m.start():end] if hidden == v else back(hidden)]
        at = end
    return "".join(out) + text[at:]


INSERT_RE = re.compile(r"(insert[ \t]+into[ \t]+[\w.\"]+[ \t]*)\(([^()]*)\)(\s*values\s*)((?:\((?:'(?:[^']|'')*'|[^()'])*\)[ \t]*,?\s*)+)", re.I)


def _insert(m: re.Match) -> str:
    """INSERT 文: 列の並びで伏せる列の位置を決め、その位置の値を伏せる。"""
    cols = [c.strip(' "') for c in m.group(2).split(",")]

    def row(r: re.Match) -> str:
        vals = re.findall(r"(?:'(?:[^']|'')*'|[^,'])+", r.group(1))
        return "(" + ",".join(re.sub(r"\S.*", f"'{MASK}'", v, flags=re.S) if i < len(cols) and hides(cols[i], v.strip()) and v.strip().lower() not in ("null", "''", "true", "false", f"'{MASK}'") else v for i, v in enumerate(vals)) + ")"
    return f"{m.group(1)}({m.group(2)}){m.group(3)}" + re.sub(r"\(((?:'(?:[^']|'')*'|[^()'])*)\)", row, m.group(4))


def _quoted(v: str) -> tuple[str, str]:
    """値の前後の引用符（JSON の中の JSON の \\" も）。"""
    m = re.match(r"^(\\*[\"'])", v)
    q = m.group(1) if m else ""
    return q, q if q and len(v) >= 2 * len(q) and v.endswith(q) else ""


def _pairs(text: str) -> str:
    out, at = [], 0
    while m := PAIR_RE.search(text, at):
        out.append(text[at:m.end()])
        at = m.end()
        name = m.group(1).strip("\\\"'[]")
        got = VALUE_RE.match(text, at) if is_personal(name) else None
        if got and not hides(name, {} if got.group(0)[:1] in tuple("[{") else got.group(0)):
            got = None
        if not got:   # 伏せる名前でなければ、値の中を続けて見る（入れ子の JSON・URL の問合せ）
            continue
        v, at = got.group(0), got.end()
        if v[:1] in tuple("[{"):   # 括弧の値は、対になる閉じ括弧まで（入れ子と、次の行に続く形も）。閉じていなければ続きの行まで
            at = _close(text, got.start())
            if at < 0:
                at = text.find("\n", got.start())
                at = len(text) if at < 0 else at
                while more := MORE_LINE_RE.match(text, at):
                    at = more.end()
            out.append(MASK)
            continue
        unit = re.match(r"[ \t]*(文字|桁|分|秒|日|時間|回|件|個|字)", text[at:at + 6]) if v.isdigit() and len(v) <= 3 else None
        if DONE_RE.match(v) or NOT_VALUE_RE.match(v) or unit or not v.strip("\\\"'"):
            out.append(v)
            continue
        q, end = _quoted(v)
        if not q and v[:1] not in "[{" and not SECRET_RE.search(name) and (more := MORE_RE.match(text, at)):
            at = more.end()
        out.append(q + MASK + end)
    return "".join(out) + text[at:]


WHOLE = MASK + "（伏せきれない値があるので、行ごと伏せた）"


def _text(text: str) -> str:
    """文字を伏せる。変わらなくなるまで通し、それでも見つける側（evidence_leaks）が鳴る行は、行ごと伏せる（値の一部を残さない・直しようの無い誤りにしない）。"""
    for _ in range(4):
        done, text = text, _once(text)
        if text == done:
            break
    if not EL.in_text(text):
        return text
    text = "\n".join(WHOLE if EL.in_text(ln) else ln for ln in text.split("\n"))
    return WHOLE if EL.in_text(text) else text


def _once(text: str) -> str:
    text = INSERT_RE.sub(_insert, _structs(clean(text)))
    for rx, to in SHAPES:
        text = rx.sub(to, text)

    def sql(m: re.Match) -> str:
        if MASK in m.group(3) or not any(hides(m.group(1), x) for x in re.findall(r"'((?:[^'\n]|'')*)'", m.group(3)) or [""]):
            return m.group(0)
        return m.group(1) + m.group(2) + (f"('{MASK}')" if m.group(3)[0] == "(" else f"'{MASK}'")
    return _pairs(SQL_RE.sub(sql, text))


def scrub(v, personal: list[str] | tuple = ()):
    """伏せた値（文字・dict・list の中まで）。伏せる名前のキーの値は丸ごと、ほかの文字は値の形で伏せる。2 回通しても変わらない。
    ファイル（put_json・put_log）と Excel（evidence_book の入口と出口）は、どれもこの関数を通る。"""
    if isinstance(v, str):
        return _text(v)
    if isinstance(v, dict):
        out: dict = {}
        said = next((str(v[k]) for k in ("name", "key", "header", "field") if isinstance(v.get(k), str) and is_personal(v[k])), "")   # {"name": "Cookie", "value": "…"}
        label = any(k in v for k in ("value", "values", "val"))   # {"name": "order_no", "value": …} の name は、項目の名前で人の名前ではない
        for k, x in v.items():
            if k == "name" and label and isinstance(x, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.\-]{0,60}", x) and k not in (personal or ()):
                out[k] = scrub(x)
                continue
            hide = hides(k, x, personal) or said and k in ("value", "values", "val") and hides(said, x)
            name = scrub(k) if isinstance(k, str) else k
            out[name if name not in out else f"{name}（{len(out) + 1}）"] = (x if x in (None, "", MASK) else MASK) if hide else scrub(x, personal)
        return out
    if isinstance(v, (list, tuple)):
        pairs = isinstance(v, list) and len(v) > 0 and all(isinstance(x, (list, tuple)) and len(x) == 2 and isinstance(x[0], (str, bytes)) for x in v)   # [["cookie", "…"], …]
        return type(v)(_pair(x) if pairs else scrub(x, personal) for x in v) if type(v) is list or not _is_pair(v) else _pair(v)
    return v


def _is_pair(v) -> bool:
    return len(v) == 2 and isinstance(v[0], (str, bytes)) and isinstance(v[1], (str, bytes))


def _pair(v):
    """名前と値の組。名前が伏せる物なら値を伏せる。"""
    name = v[0].decode("utf-8", "replace") if isinstance(v[0], bytes) else v[0]
    return type(v)((v[0], v[1] if v[1] in (None, "", b"", MASK) else MASK)) if hides(name, v[1].decode("utf-8", "replace") if isinstance(v[1], bytes) else v[1]) else type(v)(scrub(x) for x in v)


def mask_log(line: str) -> str:
    """ログの 1 行を伏せる。"""
    return scrub(line)


def _cleaned(v):
    return clean(v) if isinstance(v, str) else {k: _cleaned(x) for k, x in v.items()} if isinstance(v, dict) else type(v)(_cleaned(x) for x in v) if type(v) in (list, tuple) else v


def leaks(v, personal: list[str] | tuple = ()) -> bool:
    """伏せていない値が残っているか（端末の色や制御文字だけの違いは数えない）。
    伏せ直して変わる物のほかに、別の作りの見つける側（evidence_leaks）でも見る（伏せる側の漏れは、伏せ直しても変わらないので見つからない）。"""
    return EL.found(_cleaned(v)) or scrub(v, personal) != _cleaned(v)


def scrub_table(t: dict, personal: list[str] | tuple = ()) -> dict:
    """DB の記録の 1 表。行（before・after）は列の名前でも伏せ、列の論理名（labels）などは値の形だけで伏せる。"""
    names = {k: [str(c) for c in t[k]] if isinstance(t[k], list) else t[k] for k in ("key",) if k in t}
    if isinstance(t.get("labels"), dict):
        names["labels"] = {k: scrub(x) if isinstance(x, str) else x for k, x in t["labels"].items()}
    return {**{k: scrub(x, personal if k in ("before", "after") else ()) for k, x in t.items() if k not in names}, **names}


def put_json(path: pathlib.Path, v: dict, append: bool = False) -> None:
    """記録の JSON を書く唯一の口（append は results.jsonl に 1 行足す）。必ず伏せてから書く。"""
    if "tables" in v:
        v = {**scrub({k: x for k, x in v.items() if k != "tables"}), "tables": [scrub_table(t) for t in v["tables"]]}
    else:
        v = scrub(v)
    with path.open("a" if append else "w", encoding="utf-8") as f:
        f.write(json.dumps(v, ensure_ascii=False, indent=None if append else 1) + "\n")


def put_log(path: pathlib.Path, lines: list[str]) -> None:
    """ログを書く唯一の口。必ず伏せてから書く（秘密鍵のように行をまたぐ物があるので、全部をつないで見る）。"""
    with path.open("w", encoding="utf-8") as f:
        f.write(scrub("".join(ln + "\n" for ln in lines)))


def entities(root: pathlib.Path) -> dict[str, dict]:
    """表の名前 → {name, key（主キーの列）, personal（personal: true の列）, labels（列 → 論理名）}。specs/design/*/entities/*.yaml から。"""
    out = {}
    for p in sorted(root.glob("specs/design/*/entities/*.yaml")):
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        if not isinstance(d, dict) or not d.get("table"):
            continue
        attrs = [a for a in d.get("attributes") or [] if isinstance(a, dict)]
        out[str(d["table"])] = {"name": str(d.get("name") or ""), "key": [str(a["column"]) for a in attrs if a.get("pk") and a.get("column")],
                                "personal": [str(a["column"]) for a in attrs if a.get("column") and (a.get("personal") or STAFF_RE.search(str(a.get("fk") or "").split(".")[-1]) or is_personal(label := str(a.get("name") or "")) and _kind(label) != "user" and not any(rx.search(label) for rx, _ in PLAIN))],   # 略した列の名前（tanto_nm・col_07）は、論理名で分かる
                                "labels": {str(a["column"]): str(a.get("name") or "") for a in attrs if a.get("column") and a.get("name")}}
    return out


def mask_rows(rows: list[dict], personal: list[str] | tuple = ()) -> tuple[list[dict], list[str]]:
    """DB の行を伏せる。値を伏せた列の名前も返す。"""
    out = [scrub(r, personal) for r in rows]
    return out, sorted({c for r in rows for c in r if hides(c, r[c], personal)} | {c for r, o in zip(rows, out) for c in r if o[c] != _cleaned(r[c])})


def row_marks(before: list[dict], after: list[dict], key: list[str]) -> dict:
    """伏せる前の値で決める、行の結び付きと変わった列。{ids: {before: [番号], after: [番号]}, changed: {番号: [列]}}。
    伏せた後では、主キーが伏せる列の行が 1 つに潰れ、伏せた列だけの変化が見えない。値の控え（ハッシュ）は、元の値を当てられるので残さない。"""
    ident = (lambda r: json.dumps([r.get(k) for k in key], ensure_ascii=False, default=str)) if key else (lambda r: json.dumps(r, ensure_ascii=False, sort_keys=True, default=str))
    no: dict[str, int] = {}
    ids = {side: [no.setdefault(ident(r), len(no) + 1) for r in rows] for side, rows in (("before", before), ("after", after))}
    old = dict(zip(ids["before"], before))
    changed = {}
    for n, r in zip(ids["after"], after):
        cols = [c for c in {**old.get(n, r), **r} if old.get(n, r).get(c) != r.get(c)]
        if cols:
            changed[str(n)] = cols
    return {"ids": ids, "changed": changed}


def no_actual(v) -> bool:
    """実際の値が無い・空か（0 と False は値）。"""
    return v is None or v in ([], {}) or not str(v).strip()


def request_id(it: str, pattern: str, no: int, kind: str = "S") -> str:
    p = int(pattern[1:]) if pattern[1:].isdigit() else 0
    return f"{it}_P{p:02d}_{kind}{no:02d}" if kind == "S" else f"{it}_P{p:02d}_{kind}{no}"


# PostgreSQL の予約語（列の名前にそのまま書けない物と、書くと別の意味になる物）。ほかの名前は囲まずに出す
RESERVED = frozenset("all analyse analyze and any array as asc asymmetric both case cast check collate column constraint create current_catalog current_date "
                     "current_role current_time current_timestamp current_user default deferrable desc distinct do else end except false fetch for foreign from grant "
                     "group having in initially intersect into lateral leading limit localtime localtimestamp not null offset on only or order placing primary "
                     "references returning select session_user some symmetric system_user table then to trailing true union unique user using variadic when where window with".split())


def sql_name(name: str) -> str:
    return f'"{name.lower()}"' if name.lower() in RESERVED else name


class Recorder:
    """1 回の実施（out/evidence/<回>/）の記録係。run.json を書き、手順ごとに results.jsonl に 1 行足す。"""

    def __init__(self, root: pathlib.Path, evdir: pathlib.Path, meta: dict, runner: Callable[[list[str]], str] | None = None,
                 compose: list[str] | None = None, api: str = "api", db: str = "db", clock: Callable[[], str] | None = None):
        self.root, self.dir, self.meta = pathlib.Path(root), pathlib.Path(evdir), scrub(dict(meta))
        self.run = runner or _run
        self.compose = compose or ["docker", "compose"]
        self.api, self.db, self.clock = api, db, clock or _now
        self.ent = entities(self.root)
        mode = MODES.get(os.environ.get("EXTERNAL_IF_MODE", ""))
        if mode and self.meta.setdefault("with", mode) != mode:
            raise ValueError(f"回の頭の with（{self.meta['with']}）が、環境変数 EXTERNAL_IF_MODE の相手（{mode}）と違う")
        if self.meta.get("with", REAL) not in (REAL, MOCK):
            raise ValueError(f"回の頭の with（外部結合の相手）は {REAL}・{MOCK} のどちらかで書く: {self.meta['with']!r}")
        self.outer = external_ids(self.root)
        _head_check(self.meta)
        used = [f for f in ("run.json", "results.jsonl") if (self.dir / f).exists()]
        if used:   # 使い回すと、前の版の記録が今の版の結果に見える
            raise FileExistsError(f"{self.dir} には前の回の記録（{'・'.join(used)}）がある。回ごとに新しいフォルダにする"
                                  "（1 回の実施で Recorder は 1 つ。pytest なら scope=\"session\" の fixture で作る）")
        self.dir.mkdir(parents=True, exist_ok=True)
        self._spec: dict[tuple[str, str], str] = {}
        put_json(self.dir / "run.json", self.meta)

    # -- 取る
    def select(self, table: str, where: str = "", newest: int | None = None) -> tuple[list[dict], int]:
        """表の行（主キーの降順。新しい行を必ず含める）と、条件に合う行の全体の数。取る数は newest か ROW_LIMIT まで。"""
        if not IDENT_RE.match(table or ""):
            raise ValueError(f"表の名前が識別子でない: {table!r}")
        if where and BAD_WHERE_RE.search(where):
            raise ValueError(f"条件に SELECT 以外の字がある: {where!r}")
        key = self.ent.get(table, {}).get("key") or []
        order = ", ".join(f"{sql_name(k)} desc" for k in key) if key else "1"
        name = ".".join(f'"{x}"' for x in table.lower().split("."))   # 予約語（user・order など）の表でも取れる。囲まない時と同じ名前になるよう小文字にする
        cond = f" where ({where})" if where else ""
        limit = int(newest) if newest else ROW_LIMIT
        sql = (f"select json_build_object('rows', coalesce(json_agg(t), '[]'), 'total', (select count(*) from {name}{cond})) "
               f"from (select * from {name}{cond} order by {order} limit {limit}) t")
        out = self.run(self.compose + ["exec", "-T", self.db, "sh", "-c",
                                       'psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" '
                                       '-c "set default_transaction_read_only = on" -c "$0"', sql])
        got = json.loads(out.strip() or "[]")   # json_agg は行の間に改行を入れるので、全部をつないだまま読む
        if isinstance(got, dict):
            rows = got.get("rows") if isinstance(got.get("rows"), list) else []
            return rows, int(got.get("total") or len(rows))
        return (got, len(got)) if isinstance(got, list) else ([], 0)

    def logs(self, since: str, until: str, rid: str | None) -> list[str]:
        out = self.run(self.compose + ["logs", "--no-color", "--timestamps", "--since", since, "--until", _plus_second(until), self.api])
        lines = [ln for ln in out.splitlines() if ln.strip()]
        return [ln for ln in lines if rid in ln] if rid else lines

    # -- 記録
    def _partner(self, it: str) -> None:
        """外部結合の記録には、相手が本物か模擬かが要る（無いと、模擬で通った物と本物で済んだ物を見分けられない）。"""
        if it in self.outer and not self.meta.get("with"):
            raise ValueError(f"{it} は外部結合のシナリオ。相手を決めてから回す（環境変数 EXTERNAL_IF_MODE=partner か mock、または回の頭の with に {REAL} か {MOCK}）")

    def _append(self, rec: dict) -> None:
        k = (str(rec.get("it")), str(rec.get("pattern")))
        if k not in self._spec:   # 仕様の文は 1 回の間に変わらない前提で、最初に読んだ控えを使う
            got = spec_pattern(self.root, *k)
            self._spec[k] = spec_sha(*got) if got else ""
        rec = {**rec, "run_sha": run_sha(self.meta), **({"spec_sha": self._spec[k]} if self._spec[k] else {})}
        put_json(self.dir / "results.jsonl", rec, append=True)

    def _shot(self, page, name: str, mask: list | None = None, **kw) -> str | None:
        """画面を撮る。mask は Playwright の locator の一覧（その所を塗って撮る。架空でないデータが映る所に使う）。"""
        if page is None:
            return None
        page.screenshot(path=str(self.dir / name), **SHOT, **kw, **({"mask": list(mask)} if mask else {}))
        return name

    def _manual(self) -> dict:
        """操作マニュアルの原本。無い・読めないときは空（書きかけの原本で、画面の試験を落とさない。形の誤りは spec_check が出す）。"""
        p = self.root / MANUAL
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
        except yaml.YAMLError:
            return {}
        return d if isinstance(d, dict) else {}

    def _texts(self, it: str, pattern: str, no: int, mark: str) -> list[str]:
        """この写しのこの印を指している手順の文の指紋。原本がまだ指していなければ空。"""
        ref = re.compile(rf"{re.escape(it)}_P0*{pattern[1:]}_S0*{no}")
        steps = [s for i in self._manual().get("items") or [] if isinstance(i, dict) for s in i.get("steps") or [] if isinstance(s, dict)]
        return sorted({step_sha(s.get("do")) for s in steps
                       if ref.fullmatch(str(s.get("shot") or "").strip()) and str(s.get("mark") or "").strip() in ("", mark)})

    def _words(self, page) -> dict:
        """撮った画面の試験用の字。字の種類だけを記録し、画面の文は残さない。読めなかった時は null（確かめていないことを残す）。"""
        if not callable(getattr(page, "evaluate", None)):
            return {}
        try:
            text = str(page.evaluate(WORDS_JS))
        except MemoryError:
            raise
        except Exception:   # 画面の移り変わりの途中などで読めなくても、試験は落とさない
            return {"test_words": None}
        more = self._manual().get("shot_ng_words")
        words = [*TEST_WORDS, *((str(w), re.escape(str(w))) for w in (more if isinstance(more, list) else []) if str(w).strip())]
        return {"test_words": [name for name, shape in words if re.search(shape, text, re.I)]}

    def _screen(self, screen: str) -> dict:
        """記録に足す画面の番号と定義の控え。画面一覧に無い番号は、書き間違いとして止める。"""
        if not screen:
            return {}
        sha = screen_sha(self.root, screen)
        if not sha:
            raise ValueError(f"screen の {screen} が画面一覧（{SCREEN_LIST}）にも画面詳細にも無い")
        return {"screen": screen, "screen_sha": sha}

    def _guide(self, page, name: str, marks: list, mask: list | None, step: tuple[str, str, int]) -> dict:
        """操作の前の写しと、印を付ける所の場所（写しの画素。css の 1 px = 写しの 1 画素）。"""
        marks[0][1].scroll_into_view_if_needed()
        got = []
        for label, locator in marks:
            box = locator.bounding_box()
            if not box:
                raise ValueError(f"印を付ける所「{label}」が画面に見えない（操作の前の画面で見える所を指す）")
            one = {"mark": label, "box": [round(box[k]) for k in ("x", "y", "width", "height")]}
            if callable(getattr(locator, "evaluate", None)):
                part = locator.evaluate(PART_JS)
                one.update(part=str(part.get("name") or ""), kind=str(part.get("kind") or ""))   # 欄の名前を name にすると、伏せ字の対象になる
                if part.get("hidden"):
                    one["hidden"] = True
                if (same := int(part.get("same") or 1)) > 1:
                    one["same"] = same
            if texts := self._texts(*step, label):
                one["texts"] = texts
            got.append(one)
        image = f"{name}_before.png"
        self._shot(page, image, mask, scale="css")
        w, h = _png_size(self.dir / image)
        for m in got:
            x, y, bw, bh = m["box"]
            if m.get("hidden"):   # 隠れた部品は、撮影を止めずに控える（印は付けずに知らせる）
                continue
            if x < -1 or y < -1 or x + bw > w + 1 or y + bh > h + 1:
                raise ValueError(f"印を付ける所「{m['mark']}」が写し（{w}×{h}）の外にある（1 枚の写しに収まる所を指すか、手順を分ける）")
        return {"image": image, "marks": got, **self._words(page)}

    def _seal(self, rec: dict) -> None:
        """記録の行に、指すファイル（画像・ログ・DB の記録）の sha256 を書く。撮った後の差し替えを check が見つける（レビューの指摘 8）。"""
        names = [str(rec[k]) for k in ("image", "log", "db") if rec.get(k)] + ([str(rec["guide"]["image"])] if rec.get("guide") else [])
        sums = {f: sha256(self.dir / f) for f in names if (self.dir / f).is_file()}
        if sums:
            rec["sha256"] = sums

    def _free(self, name: str) -> str:
        """この回でまだ使っていないファイルの名前（拡張子なし）。同じ手順を撮り直しても、前の画像・ログ・DB を上書きしない。"""
        n, out = 1, name
        while any((self.dir / f"{out}{x}").exists() for x in (".png", ".log", ".db.json", "_before.png")):
            n += 1
            out = f"{name}_{n}回目"
        return out

    @contextlib.contextmanager
    def step(self, it: str, pattern: str, no: int, page=None, db: list[dict] | None = None, log: bool = True,
             rid: str | None = "auto", scenario: str = "", mask: list | None = None, screen: str = "", mark=None) -> Iterator[str]:
        """手順 no の前に DB を取り、手順（with の中）の後に画面・ログ・DB を取って記録に 1 行足す。yield は要求の ID。
        screen はマニュアルに載る写し（mark があれば操作の前、無ければ操作の後）の画面の番号。mark は操作の前の画面で印を付ける所。"""
        self._partner(it)
        name = request_id(it, pattern, no, "S")
        rid = name if rid == "auto" else rid
        db = list(db or [])
        for d in db:   # 取る前に形を確かめる（途中で落ちて前だけの記録を残さない）
            if not isinstance(d, dict) or set(d) - {"table", "where", "newest"}:   # wher と書いて表全体を取らない
                raise ValueError(f"取る表の指定は table・where・newest で書く: {d!r}")
            if not IDENT_RE.match(str(d.get("table") or "")) or (d.get("where") and BAD_WHERE_RE.search(str(d["where"]))):
                raise ValueError(f"取る表の指定が正しくない: {d!r}")
        extra, marks, fixed = self._screen(screen), _marks(mark), None
        if marks:
            if page is None or not screen:
                raise ValueError("mark を渡すときは page と screen（画面の番号）も渡す")
            fixed = self._free(name)
            extra["guide"] = self._guide(page, fixed, marks, mask, (it, pattern, no))
        self._append({"kind": "begin", "it": it, "pattern": pattern, "no": no, "at": _now()})   # 終わりの行が無ければ、途中で落ちたと分かる
        before = {i: self.select(str(d["table"]), str(d.get("where") or ""), d.get("newest")) for i, d in enumerate(db)}
        start = self.clock()
        stop: dict = {}
        try:
            yield rid or ""
        except BaseException as e:   # 手順で止まっても記録の行は残す（指摘 2）。例外はどれも投げ直す
            stop = stop_mark(e)
            raise
        finally:
            self._after(it, pattern, no, fixed or self._free(name), rid, start, page, db, log, before, scenario, stop, mask, extra)

    def _after(self, it: str, pattern: str, no: int, name: str, rid: str | None, start: str, page, db: list[dict], log: bool,
               before: dict, scenario: str, stop: dict, mask: list | None = None, extra: dict | None = None) -> None:
        """手順の後に取る物。止まった手順（error あり）では、取るのに失敗しても元の例外を隠さず、失敗を記録に書く。
        中断（aborted）と飛ばし（skipped）では画面・ログ・DB を取りにいかない（Ctrl-C の後に待たせない）。印だけ残す。"""
        end = self.clock()
        rec: dict = {"kind": "step", "it": it, "pattern": pattern, "no": no, "at": end, **stop, **(extra or {})}
        if scenario:
            rec["scenario"] = scenario
        error = stop.get("error", "")
        if stop and not error:
            self._seal(rec)
            self._append(rec)
            return
        try:
            self._take(rec, name, rid, start, end, page, db, log, before, mask)
        except Exception as e:
            rec["capture_error"] = short(f"{type(e).__name__}: {e}")
            if not error:   # 行は残してから投げ直す（行が無いと、前の回の結果が出てしまう）
                self._seal(rec)
                self._append(rec)
                raise
        self._seal(rec)
        self._append(rec)

    def _take(self, rec: dict, name: str, rid: str | None, start: str, end: str, page, db: list[dict], log: bool, before: dict,
              mask: list | None = None) -> None:
        img = self._shot(page, f"{name}.png", mask)
        if img:
            rec["image"] = img
            rec.update(self._words(page))
        if log:
            lines = self.logs(start, end, rid)
            put_log(self.dir / f"{name}.log", lines)
            rec["log"] = f"{name}.log"
        if db:
            tables, masked = [], set()
            for i, d in enumerate(db):
                t = str(d["table"])
                personal = self.ent.get(t, {}).get("personal") or []
                rows_b, total_b = before[i]
                rows_a, total_a = self.select(t, str(d.get("where") or ""), d.get("newest"))
                b, mb = mask_rows(rows_b, personal)
                a, ma = mask_rows(rows_a, personal)
                masked |= set(mb) | set(ma)
                entry = {"table": t, "name": self.ent.get(t, {}).get("name", ""), "where": str(d.get("where") or ""),
                         "key": self.ent.get(t, {}).get("key") or [], "labels": self.ent.get(t, {}).get("labels") or {},
                         "total_before": total_b, "total_after": total_a,
                         "truncated": len(rows_b) < total_b or len(rows_a) < total_a, "before": b, "after": a,
                         **row_marks(rows_b, rows_a, self.ent.get(t, {}).get("key") or [])}
                if d.get("newest"):
                    entry["newest"] = int(d["newest"])
                tables.append(entry)
            put_json(self.dir / f"{name}.db.json", {"tables": tables, "masked": sorted(masked)})
            rec["db"] = f"{name}.db.json"

    def expect(self, it: str, pattern: str, no: int, actual: str, result: str, page=None, mask: list | None = None, screen: str = "") -> None:
        """期待値 no の確かめ（actual と OK・NG）。page を渡すと確かめた画面も残す。screen はその画面の番号（操作マニュアルに載せる写し）。"""
        if result not in ("OK", "NG"):
            raise ValueError("result は OK か NG")
        if no_actual(actual):
            raise ValueError("actual（実際の値）が空。画面・API・DB で見た値を入れる（何を見て OK としたか分からない記録は成績書で OK にならない）")
        self._partner(it)
        rec = {"kind": "expect", "it": it, "pattern": pattern, "no": no, "actual": actual, "result": result, "at": self.clock(), **self._screen(screen)}
        img = self._shot(page, f"{self._free(request_id(it, pattern, no, 'E'))}.png", mask)
        if img:
            rec["image"] = img
            rec.update(self._words(page))
        self._seal(rec)
        self._append(rec)


if __name__ == "__main__":   # 道具として直接は呼ばない（E2E から import する）
    sys.exit("evidence_capture は E2E のテストから import して使う（使い方は先頭の説明）")
