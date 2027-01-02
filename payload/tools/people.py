"""people — 人の ID（SH-NN）を、人が読む面では呼び名に置き換える。

オーナーの方針（2026-12-19）: 「誰」を ID で見せない。「SH-16」ではなく「開発側の PM」と書く（視認性が悪くなるため）。
原本の YAML は ID を持ったまま（つなぐため）。HTML・PowerPoint・Excel・図の生成器は、人を出す所で必ずこの部品を通す。

    import people
    pp = people.load(root)            # stakeholders.yaml を読む（無ければ空。そのときは ID をそのまま返す）
    pp.name("SH-16")                  # -> "開発側の PM"
    pp.humanize("SH-02・SH-08 が登録する")   # -> "営業事務・医療機関の担当者 が登録する"
    pp.names(["SH-01", "SH-02"])      # -> ["営業", "営業事務"]

呼び名は stakeholders.yaml の行の label → role → name の順（label は図に入る短い名前）。
表の狭い列（WBS のチーム・担当者）は abbr → label → role → name の順（abbr は 8 字までの略した呼び名。任意）。
"""
from __future__ import annotations

import pathlib
import re
import id_shapes

import source_yaml as yaml

PEOPLE_FILE = "docs/01-requirements/02-business/stakeholders.yaml"
SH_ID = re.compile(rf"\b{id_shapes.of('SH')}\b")
# ID の後ろに付く読み手に不要な札（「SH-08・推定」の「推定」は呼び名の後ろの小さな札で出すので、ここでは消さない）

# 名前を差し込んだ所の空白を詰める条件に使う字。詰めるのは、ID が英数字だから入れた空白だけ
JP_CHAR = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff々]")   # かな・漢字
HIRAGANA = re.compile(r"[\u3041-\u309f]")
ZEN_MARK = "、。，．・：；？！…‥（）「」『』［］【】〈〉《》〔〕｛｝〜～／｜＝"   # 全角の記号
PARTICLE_END = "はがをにへとでのやもからてばずど"   # 助詞・接続で終わる平仮名（「り」「み」「せ」「い」で終わるのは名詞が多い）


def jp_edge(ch: str) -> bool:
    """名前の端の字が、前後の日本語と空白なしで並べられる字か（英数字・半角の記号なら False）。"""
    return bool(JP_CHAR.match(ch)) or ch in ZEN_MARK


def joins_left(body: str, name: str) -> bool:
    """body（空白を落とした前の文）と、続けて差し込む name の間の空白を詰めるか。
    名詞（漢字・カタカナ・平仮名で終わる名詞）の後ろの空白は区切り（「詳細 業務要件定義書」）なので残す。"""
    return bool(body) and bool(name) and jp_edge(name[0]) and (body[-1] in PARTICLE_END or body[-1] in ZEN_MARK)


def joins_right(name: str, rest: str) -> bool:
    """差し込んだ name と、rest（空白を落とした後ろの文）の間の空白を詰めるか。
    後ろが漢字・カタカナなら区切り（「受注の確定 ロット番号の読み取り」）なので残す。"""
    return bool(name) and bool(rest) and jp_edge(name[-1]) and (bool(HIRAGANA.match(rest[0])) or rest[0] in ZEN_MARK)


def put_names(s: str, pattern: re.Pattern, repl) -> str:
    """pattern に当たる所を repl(m) に置き換える。repl は (置き換えた文字, 名前を差し込んだか) を返す。
    名前を差し込んだ所は、前後の半角の空白が ID のためだけのもの（joins_left・joins_right）なら詰める。
    「FN-007 を通す」の空白は ID が英数字だから入れたもので、名前にすると余るため。置き換えない所はそのまま。"""
    out, last = [], 0
    for m in pattern.finditer(s):
        new, named = repl(m)
        pre, end = s[last:m.start()], m.end()
        if named:
            body = pre.rstrip(" ")
            if joins_left(body, new):
                pre = body
            rest = s[end:].lstrip(" ")
            if joins_right(new, rest):
                end = len(s) - len(rest)
        out.append(pre + new)
        last = end
    out.append(s[last:])
    return "".join(out)


NO_NAME = "名前は未確認"
NOT_A_NAME = re.compile(r"|P-\d+|未定|未確認|TBD|検討中|-|—")   # 空・伏せ字（hooks の H13 の印）・まだ決まっていない値


STANDING = ("開発側の PM", "発注元の承認者")   # 表に行が無くても人の名前でないと分かる、決まった立場の言い方（ほかに所属の 4 つ org_layout.SIDES）


class People:
    def __init__(self, rows: list[dict] | None = None):
        self.by_id: dict[str, dict] = {}
        for r in rows or []:
            if isinstance(r, dict) and r.get("id"):
                self.by_id[str(r["id"]).strip()] = r

    def name(self, pid, short: bool = False) -> str:
        """ID を呼び名に。知らない ID はそのまま返す（検査が別に拾う）。short=True なら図の短い名前（label）を先に。"""
        key = str(pid or "").strip()
        r = self.by_id.get(key)
        if not r:
            return key
        order = ("label", "role", "name") if short else ("role", "label", "name")
        for k in order:
            v = r.get(k)
            if v and str(v).strip():
                return str(v).strip()
        return key

    def byname(self, pid) -> str:
        """人の ID を名前に（表紙・改版履歴・担当の欄だけで使う。本文の文は name() の呼び名）。
        名前を引く入口はここ 1 か所。参画者の表の持ち方が変わったら、ここだけを直す。
        名前が無い・伏せ字（H13）・未定なら「役割（名前は未確認）」、表に無い ID は「名前は未確認」（ID も空も出さない）。
        ID でない文字は、表の人を指す物（knows）だけをそのまま返す。表に無い人の名前は「名前は未確認」。"""
        import kickoff   # 名前があるかの判定（伏せ字・未定の語）は、ステークホルダー一覧・体制図と同じ物を使う
        key = str(pid or "").strip()
        r = self.by_id.get(key)
        if not r:
            return key if self.knows(key) else NO_NAME
        name, role = str(r.get("name") or "").strip(), str(r.get("role") or r.get("label") or "").strip()
        if NOT_A_NAME.fullmatch(name) or not kickoff.has_name(r):
            return f"{role}（{NO_NAME}）" if role else NO_NAME
        same = sum(str(x.get("name") or "").strip() == name for x in self.by_id.values()) > 1
        return f"{name}（{role}）" if same and role else name   # 名前がまったく同じ人は役割で見分ける

    def known_as(self, pid) -> set[str]:
        """その人を指す書き方（名前・役割・短い名前・部署。空白は落とす）。人が手で書いた記録と突き合わせるときに使う。"""
        r = self.by_id.get(str(pid or "").strip()) or {}
        return {re.sub(r"\s+", "", str(x)) for x in (self.byname(pid), *(r.get(k) for k in ("name", "role", "label", "abbr", "dept"))) if x}

    def knows(self, text) -> bool:
        """ID の代わりに書いた文字が、参画者の表の人（役割・短い名前・部署・名前）か、決まった立場を指すか。伏せ字と未定の語は指さない。"""
        import kickoff
        import org_layout
        said = re.sub(r"\s+", "", str(text or ""))
        if not kickoff.has_name({"name": said}):
            return False
        return said in {re.sub(r"\s+", "", x) for x in (*STANDING, *org_layout.SIDES)} or any(said in self.known_as(i) for i in self.by_id)

    def with_org(self, pid) -> str:
        """表紙に出す名前。所属（側と部署）を（ ）で添える。改版履歴の行は byname だけでよい。"""
        r = self.by_id.get(str(pid or "").strip()) or {}
        org = " ".join(str(r[k]).strip() for k in ("side", "dept") if str(r.get(k) or "").strip())
        return self.byname(pid) + (f"（{org}）" if org else "")

    def abbr(self, pid) -> str:
        """表の狭い列（WBS のチーム・担当者）の呼び名: abbr → label → role → name の順。知らない ID はそのまま。"""
        key = str(pid or "").strip()
        r = self.by_id.get(key)
        if not r:
            return key
        for k in ("abbr", "label", "role", "name"):
            v = r.get(k)
            if v and str(v).strip():
                return str(v).strip()
        return key

    def names(self, ids, short: bool = False) -> list[str]:
        if ids is None:
            return []
        if isinstance(ids, (str, int)):
            ids = [ids]
        return [self.name(i, short) for i in ids]

    def humanize(self, text, short: bool = False) -> str:
        """文の中の SH-NN を呼び名に置き換える。「営業事務（SH-02）」のように呼び名と ID が並んでいれば ID の括弧ごと消す。"""
        if text is None:
            return ""
        s = str(text)
        if not SH_ID.search(s):
            return s
        # 「呼び名（SH-02）」「呼び名(SH-02)」→「呼び名」
        s = re.sub(rf"\s*[（(]\s*{id_shapes.of('SH')}(?:\s*[・、,]\s*{id_shapes.of('SH')})*\s*[）)]", "", s)
        # 「開発側の PM SH-16」「経営層 SH-07」のように呼び名（の頭）の後ろに ID が並ぶ形は、呼び名を二重にしない
        out, last = [], 0
        for m in SH_ID.finditer(s):
            name = self.name(m.group(0), short)
            pre, end = s[last:m.start()], m.end()
            body = pre.rstrip()
            written = name != m.group(0) and body.endswith(name)   # 呼び名は書いてあるので、ID を消すだけ
            if written:
                pre = body
            elif name != m.group(0):
                k = next((k for k in range(len(name) - 1, 1, -1) if body.endswith(name[:k])), 0)
                if k:
                    pre = body[: len(body) - k]
                if joins_left(pre.rstrip(" "), name):
                    pre = pre.rstrip(" ")
            rest = s[end:].lstrip(" ")
            if name != m.group(0) and joins_right(name, rest):
                end = len(s) - len(rest)
            out.append(pre if written else pre + name)
            last = end
        out.append(s[last:])
        return "".join(out)

    def is_person(self, pid) -> bool:
        return str(pid or "").strip() in self.by_id


def load(root: pathlib.Path | str | None) -> People:
    if root is None:
        return People()
    p = pathlib.Path(root) / PEOPLE_FILE
    if not p.exists():
        return People()
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return People()
    return People(doc.get("items") if isinstance(doc, dict) else [])


# ---- 人以外の ID も名前に（オーナーの方針 2026-12-19: 説明の文に ID を並べない。日本語で書く） ----
#
#    names = people.load_names(root)
#    names.prose("当たった単価（FN-007）を表示する。扱いは TBD（INQ-071）")
#      -> "当たった単価を表示する。扱いは TBD"
#    names.prose("FN-007・FN-008 を通す")  -> "契約の単価の当てはめ・販売の許可の確認 を通す"
#
# 名前で言い換える ID（業務・機能・画面・人・用語・業務ルール など）は名前に置き換える。
# 参照だけの ID（問合せ・未決・RFP・決定・要望・リスク・見積の行）は、文の中では消す
# （それぞれ表の「問合せ」「出典」の列や、文の後ろの小さなリンクで出す）。
# 名前の後ろの括弧の ID（「受注の画面（FN-004）」）は括弧ごと消す。

ANY_ID = id_shapes.PEOPLE_RE
REF_ONLY = ("INQ", "Q", "RFP", "DC", "RQ", "RK", "IS", "ES", "IN", "C")   # 文から消す参照
AMBIGUOUS = ("Q", "IS", "ES", "IN", "C")   # 客先の品番・契約番号と形が同じ。案件の原本にある ID のときだけ参照とみなす
REF_WORD = {k: id_shapes.KIND_NAMES[k] for k in ("INQ", "Q", "RFP", "DC", "RQ", "RK", "IS")} | {"IN": "入力の整理"}   # 文に残すときの種類の言葉
PARTICLES = set("でにをのがはへとも")
NAME_KEYS = ("label", "name", "title", "term", "role", "item", "decision", "task", "choice", "requirement")
_SEP = r"[^\S\n]*[・、,／/][^\S\n]*"   # 改行は含めない（次の行の箇条書きの「・」は区切りでない）
REST = re.compile(r"(?:" + _SEP + ANY_ID.pattern + r")*")   # 番号の後に続く番号の並び
TAIL = re.compile(r"\s*(?:[。）)\n]|$)|" + _SEP + r"(?=\S)")   # 番号の並びの後で、文が終わるか次の文が始まる
AS_DECIDED = {"DC": "決定の記録", "INQ": "問合せ一覧", "RFP": "RFP", "RQ": "要望の一覧", "RK": "リスク管理簿", "IS": "課題管理簿"}
GONE, GONE_HEAD = "\ue001", "\ue002"   # 消した番号の印（_swap の中だけ）。HEAD は、同じ並びの後ろに名前か種類の言葉が残る物
_IDLIST = ANY_ID.pattern + r"(?:" + _SEP + ANY_ID.pattern + r")*"


class Names(People):
    def __init__(self, rows=None, people_rows=None):
        super().__init__(people_rows)
        self.label: dict[str, str] = {}
        self.known: set[str] = set()   # 原本にある ID（名前の無い行も）
        for r in rows or []:
            i = str(r.get("id", "")).strip()
            self.known.add(i)
            if not i or i in self.label:
                continue
            for k in NAME_KEYS:
                v = r.get(k)
                if isinstance(v, str) and v.strip():
                    self.label[i] = v.strip()
                    break

    @staticmethod
    def prefix(i: str) -> str:
        return i.split("-", 1)[0]

    def is_ref(self, i: str) -> bool:
        return self.prefix(i) in REF_ONLY and not self.foreign(i)

    def foreign(self, i: str) -> bool:
        """原本に無く、客先の品番かもしれない番号（消さずにそのまま残す）。"""
        return self.prefix(i) in AMBIGUOUS and i not in self.known

    def name(self, pid, short: bool = False) -> str:
        key = str(pid or "").strip()
        if key in self.by_id:
            return super().name(key, short)
        return self.label.get(key, key)

    def prose(self, text, short: bool = False) -> str:
        """説明の文の ID を日本語に。参照だけの ID は消し、名前の ID は名前に置き換える。"""
        if text is None:
            return ""
        s = str(text)
        if not ANY_ID.search(s):
            return s
        s = self._named(s)

        def paren(m):                      # （ID・ID）/（案。INQ-025 で確かめる）は中の ID の種類で決める
            inner = m.group(1)
            ids = ANY_ID.findall(inner)
            rest = ANY_ID.sub("", inner)
            rest = re.sub(_SEP.replace(r"\s*", "") + r"|で確かめる|を参照|参照|：|:", "", rest).strip(" 。・、,")
            if ids and all(self.is_ref(i) for i in ids) and not rest:
                return ""                  # 参照だけの括弧は消す
            if ids and not rest and not any(map(self.foreign, ids)):   # 名前の ID だけの括弧: 直前に名前が書いてあるので消す
                return ""
            inner2 = self._swap(inner).strip(" 　・、,。")
            return "（" + inner2 + "）" if inner2 else ""

        s = re.sub(r"\s*[（(]([^（）()]*" + ANY_ID.pattern + r"[^（）()]*)[）)]", paren, s)
        s = self._swap(s)
        s = re.sub(r"[^\S\n]{2,}", " ", s).replace(" 。", "。").replace("（）", "")
        return s.strip()

    def _named(self, s: str) -> str:
        """「ID（その ID の名前）」「ID「名前」」「ID: 名前」は名前だけにする（ID を名前に置き換えて「帳票一覧（帳票一覧）」と重ねない）。"""
        def one(m):
            got = (m.group(2) or m.group(3) or "").strip()
            return (got, True) if got == self.name(m.group(1)) != m.group(1) else (m.group(0), False)

        def before(m):   # 「ID: 名前」の「ID: 」だけを消す
            name = self.name(m.group(1))
            return ("", False) if name != m.group(1) and m.string.startswith(name, m.end()) else (m.group(0), False)
        ids = "(" + ANY_ID.pattern + ")"
        inner = r"((?:[^（）()\n]|[（(][^（）()\n]*[）)])+)"   # 名前の中の括弧は 1 段まで
        s = put_names(s, re.compile(ids + r"[^\S\n]*(?:[（(]" + inner + r"[）)]|「([^「」\n]+)」)"), one)
        return put_names(s, re.compile(ids + r"[^\S\n]*[:：][^\S\n]*"), before)

    def _swap(self, s: str) -> str:
        def one(m):
            i = m.group(0)
            if self.is_ref(i):             # 助詞が続く（「INQ-025 で確かめる」）なら種類の言葉に、そうでなければ消す
                after = s[m.end():m.end() + 3].lstrip()
                run = REST.match(s, m.end())
                rest = ANY_ID.findall(run.group(0))
                worded = rest and s[run.end():run.end() + 3].lstrip()[:1] in PARTICLES   # 並びの最後が「要望で」などの言葉になる
                gone = GONE_HEAD if worded or not all(map(self.is_ref, rest)) else GONE
                if gone == GONE and re.search(r"は\s*$|(?:^|\n)[^\S\n]*\d+[.)．][^\S\n]*$", s[:m.start()]) and TAIL.match(s, run.end()):   # 番号が文の述部（「移し方は DC-151。」）か、番号付きの行の全部
                    return AS_DECIDED.get(self.prefix(i), "別に定める資料") + "のとおり", True
                word = REF_WORD.get(self.prefix(i), "") if after[:1] in PARTICLES else ""
                lap = next((k for k in range(len(word) - 1, 1, -1) if s[:m.start()].rstrip().endswith(word[:k])), 0)   # 「入力の IN-001」は「入力の整理」
                return word[lap:] or gone, bool(word)
            name = self.name(i)
            return name, name != i
        s = put_names(s, ANY_ID, one)
        s = re.sub(rf"(?:(?<=[はがをにのとでも]) *)?{GONE_HEAD}(?:{_SEP})?", "", s)     # 後ろに名前が残る並び: 番号と、その後ろの区切り
        s = re.sub(rf"\n[^\S\n]*・[^\S\n]*{GONE}(?=\n|$)", "", s)   # 番号だけの箇条書きの行
        s = re.sub(rf"(?<=\S){_SEP}{GONE}(?={_SEP}|[^\S\n]*(?:[。）)\n]|$))", "", s)   # 並びの途中と終わり: 番号と、その前の区切り
        s = re.sub(rf"(?m)((?:^|[（(「。])[^\S\n]*(?:・[^\S\n]*)?){GONE}(?:{_SEP})?", r"\1", s)   # 文の頭: 番号と、その後ろの区切り
        s = re.sub(rf"[^\S\n]*{GONE}(?=[^\S\n]*(?:[・、。）)\n]|$))|{GONE}", "", s)   # ほかは番号だけ。後ろの区切りは次の文の物なので残す
        s = re.sub(r"。\s*(?=。)", "", s)                         # 番号だけの文（「。DC-148。」）を消した跡
        s = re.sub(r"(?:" + _SEP + r")+(?=[。、）)\s]|$)", "", s)      # 消した後に残った区切り
        s = re.sub(r"(?<=[（(])(?:" + _SEP + r"|。)+", "", s)
        s = re.sub(r"[・、]\s*(?=[・、])", "", s)
        return s


def load_names(root) -> Names:
    rows: list[dict] = []
    root = pathlib.Path(root) if root else None
    if root and (root / "docs").is_dir():
        for p in sorted((root / "docs").rglob("*.yaml")):
            try:
                doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            except (yaml.YAMLError, UnicodeDecodeError):
                continue
            stack = [doc]
            while stack:
                x = stack.pop()
                if isinstance(x, dict):
                    if isinstance(x.get("id"), str) and x.get("answer_by") != "内部":   # 内部の問合せの名前は客先向けに使わない
                        rows.append(x)
                    stack.extend(x.values())
                elif isinstance(x, list):
                    stack.extend(x)
    return Names(rows, load(root).by_id.values() if root else None)
