#!/usr/bin/env python3
"""guide_figs — 手引きの図（docs/img/*.svg）を描く。

    uv run python bin/guide_figs.py            # docs/img に書き出す
    uv run python bin/guide_figs.py --check    # 図が台本の出力と同じかと、重なり・実物に無い名前を見る（書かない）

決まり（どの図も同じ。tests/harness/test_guide_figs.py が見る）:
- 1 枚に芯を 1 つ。幅 1054・高さ 560 以内（ノートパソコンの 1 画面に入る）。狭い画面で替わる縦の図は、名前を -narrow で終え、幅 350
- 緑の枠 = 人が決める所、実線 = 進む、破線 = 直して戻る。ほかの色分けをしない
- 技術はアイコンで示す（payload/templates/icons の写し。出典は docs/img/NOTICE.md）
- 今あるものだけを描く。版・日付・件数・「予定」は書かない。hooks と道具の一覧は頁の表が持つ
- 色は図の中の CSS が持ち、明るい画面と暗い画面で切り替わる

図の足し方（1 枚 = 1 つの関数。ほかの図に触らない）:
1. 引数の無い関数を足し、Fig(幅, 高さ, 題, 説明) に box・line・icon・text・legend で描いて返す
2. FIGS に「ファイルの名前: 関数」を 1 行、tests/harness/test_guide_figs.py の NAMES に名前を 1 行足す（名前の順）
3. uv run python bin/guide_figs.py で書き出す。重なり・はみ出しが 1 件でもあれば 1 で終わる
4. 新しいアイコンを使ったら、docs/img/NOTICE.md の表に足す
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "payload/tools"))
import source_yaml as yaml  # noqa: E402

OUT = ROOT / "docs/img"
ICONS = ROOT / "payload/templates/icons"
META = {i["name"]: i for i in yaml.safe_load((ICONS / "icons.yaml").read_text(encoding="utf-8"))["icons"]}
CSS = """svg{--bg:#fff;--band:#f1f4f8;--box:#fff;--t:#1b2430;--m:#55606e;--ln:#5a6675;--bd:#aeb8c4;--h:#1a7a56;--hb:#e8f5ef}
@media (prefers-color-scheme:dark){svg{--bg:#14181e;--band:#1d242d;--box:#28313c;--t:#e8ecf1;--m:#b0bac6;--ln:#a3afbd;--bd:#566372;--h:#5cc79a;--hb:#1d3a30}}
text{font-family:"BIZ UDPGothic","Noto Sans JP","Hiragino Sans","Yu Gothic UI",sans-serif;fill:var(--t)}
.m{fill:var(--m)}.b{font-weight:700}.l{fill:none;stroke:var(--ln);stroke-width:1.8;stroke-linejoin:round}.d{stroke-dasharray:6 4}
.box{fill:var(--box);stroke:var(--bd);stroke-width:1.4}.hum{fill:var(--hb);stroke:var(--h);stroke-width:2}.band{fill:var(--band)}.p{fill:none;stroke:var(--h);stroke-width:2;stroke-linecap:round}"""
# 箱が頁へのリンクになる図にだけ足す（字の色は頁のリンクと同じ）
LINK_CSS = """
svg{--a:#1f5c7a}
@media (prefers-color-scheme:dark){svg{--a:#8cc0dd}}
a{outline:none}a .b{fill:var(--a)}a:hover .box,a:focus-visible .box{stroke:var(--a);stroke-width:3}"""


# ---------------------------------------------------------------- 描く部品
class Fig:
    def __init__(self, w: int, h: int, title: str, desc: str):
        self.w, self.h, self.title, self.desc = w, h, title, desc
        self.parts: list[str] = []
        self.icons = 0

    def raw(self, x: str) -> None:
        self.parts.append(x)

    def text(self, x, y, t, size=12, cls="", anchor="start") -> None:
        self.raw(f'<text x="{x:g}" y="{y:g}" font-size="{size}" text-anchor="{anchor}" class="{cls}">{escape(t)}</text>')

    def band(self, x, y, w, h) -> None:
        """地の帯（まとまり）。"""
        self.raw(f'<rect class="band" x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>')

    def frame(self, x, y, w, h) -> None:
        """いくつかの箱を囲む細い枠。"""
        self.raw(f'<rect class="fr" x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="none" stroke="var(--bd)"/>')

    def line(self, pts, dash=False, arrow=True, r=10) -> None:
        """角を丸めた折れ線。"""
        d = f"M{pts[0][0]:g},{pts[0][1]:g}"
        for (px, py), (x, y), (nx, ny) in zip(pts, pts[1:], pts[2:]):
            (ax, ay), (bx, by) = _toward(x, y, px, py, r), _toward(x, y, nx, ny, r)
            d += f" L{ax:g},{ay:g} Q{x:g},{y:g} {bx:g},{by:g}"
        d += f" L{pts[-1][0]:g},{pts[-1][1]:g}"
        head = ' marker-end="url(#ar)"' if arrow else ""
        self.raw(f'<path class="l{" d" if dash else ""}" d="{d}"{head}/>')

    def icon(self, name: str, x, y, z=22) -> None:
        """技術のアイコン。「人」「文書」「端末」は、この台本が描く線画。"""
        k = z / 24
        if name == "人":
            self.raw(f'<g class="p" transform="translate({x},{y}) scale({k:g})"><circle cx="12" cy="7.5" r="4.3"/><path d="M3.5,21.5 C3.5,15.5 7,13.8 12,13.8 C17,13.8 20.5,15.5 20.5,21.5 Z" stroke-linejoin="round"/></g>')
            return
        if name == "文書":
            self.raw(f'<g transform="translate({x},{y}) scale({k:g})" fill="none" stroke="var(--ln)" stroke-width="1.8" stroke-linejoin="round"><path d="M5,2 H14.5 L19.5,7 V22 H5 Z M14.5,2 V7 H19.5 M8,12 H16 M8,16 H16"/></g>')
            return
        if name == "端末":   # クラウドの頁の Claude Code。公式の絵を使わない理由は、頁の出典の表にある
            self.raw(f'<g transform="translate({x},{y}) scale({k:g})" fill="none" stroke="var(--ln)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M6,9 L9.5,12 L6,15 M12,15.5 H17"/></g>')
            return
        meta = META[name]
        svg = (ICONS / meta["file"]).read_text(encoding="utf-8")
        vb = re.search(r'viewBox="([^"]+)"', svg)
        body = re.sub(r"(?s)<\?xml.*?\?>|<title>.*?</title>|<!--.*?-->", "", re.search(r"(?s)<svg[^>]*>(.*)</svg>", svg)[1])
        self.icons += 1
        for i in sorted(set(re.findall(r'\bid="([^"]+)"', body))):   # 同じ絵を 2 度置いても id がぶつからないように番号を付ける
            new = f"i{self.icons}{i}"
            body = body.replace(f'id="{i}"', f'id="{new}"').replace(f"url(#{i})", f"url(#{new})").replace(f'"#{i}"', f'"#{new}"')
        p = z * .14
        fill = f' fill="{meta["color"]}"' if meta.get("color") else ""
        self.raw(f'<g><title>{escape(name)}</title><rect x="{x}" y="{y}" width="{z}" height="{z}" rx="{z*.2:g}" fill="#fff" stroke="var(--bd)"/><svg x="{x+p:g}" y="{y+p:g}" width="{z-2*p:g}" height="{z-2*p:g}" viewBox="{vb[1] if vb else "0 0 32 32"}"{fill}>{body.strip()}</svg></g>')

    def box(self, x, y, w, h, name, subs=(), icons=(), human=False, size=14) -> None:
        """左にアイコン（縦に積む）、右に名前と補い。human は人が決める所（緑の枠）。"""
        self.raw(f'<g class="bx" data-n="{escape(name)}"><rect class="{"hum" if human else "box"}" x="{x}" y="{y}" width="{w}" height="{h}" rx="6"/>')
        z = 22
        tall = len(icons) * z + (len(icons) - 1) * 4 if icons else 0
        for i, n in enumerate(icons):
            self.icon(n, x + 9, y + (h - tall) / 2 + i * (z + 4), z)
        cx = (x + (39 if icons else 0) + x + w - (4 if icons else 0)) / 2
        ty = y + (h - (size + len(subs) * 17)) / 2 + size * .86
        self.text(cx, ty, name, size, "b", "middle")
        for i, t in enumerate(subs):
            self.text(cx, ty + 18 + i * 17, t, 12, "m", "middle")
        self.raw("</g>")

    def page(self, stem, x, y, w, h, name, subs=(), size=14, why="") -> None:
        """手引きの頁の箱。箱の全体がその頁へのリンクになる（字の色は頁のリンクと同じ）。"""
        label = "。".join(t for t in (name, why or "".join(subs)) if t)   # 読み上げで、頁の名前と、どんなときに読むかが分かる
        self.raw(f'<a href="./{stem}.html" aria-label="{escape(label)}">')
        self.box(x, y, w, h, name, subs, size=size)
        self.raw("</a>")

    def who(self, x, y, w, name, subs=()) -> None:
        """読む人。押せる箱と見分けられるように、枠を描かない。"""
        self.icon("人", x + w / 2 - 13, y, 26)
        self.text(x + w / 2, y + 43, name, 14, "b", "middle")
        for i, t in enumerate(subs):
            self.text(x + w / 2, y + 61 + i * 17, t, 12, "m", "middle")

    def legend(self, y, x=14) -> None:
        self.raw(f'<rect class="hum" x="{x}" y="{y-11}" width="26" height="14" rx="3"/>')
        self.text(x + 33, y, "人が決める所", 12, "m")
        self.line([(x + 130, y - 4), (x + 164, y - 4)])
        self.text(x + 172, y, "進む", 12, "m")
        self.line([(x + 216, y - 4), (x + 250, y - 4)], dash=True)
        self.text(x + 258, y, "直して戻る", 12, "m")

    def svg(self) -> str:
        linked = any(p.startswith("<a ") for p in self.parts)
        role = "group" if linked else "img"   # img にすると、中のリンクが読み上げから消える
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="{role}" aria-label="{escape(self.title)}">\n'
                f"<title>{escape(self.title)}</title><desc>{escape(self.desc)}</desc>\n<style>{CSS}{LINK_CSS if linked else ""}</style>\n"
                '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path d="M0,0 L10,5 L0,10 z" style="fill:var(--ln)"/></marker></defs>\n'
                f'<rect width="{self.w}" height="{self.h}" style="fill:var(--bg)"/>\n' + "\n".join(self.parts) + "\n</svg>\n")


def _toward(x, y, ax, ay, r):
    """角 (x, y) から (ax, ay) の向きへ、丸みの分だけ離れた点。"""
    n = abs(ax - x) + abs(ay - y)
    k = min(r, n / 2) / n
    return x + (ax - x) * k, y + (ay - y) * k


# ---------------------------------------------------------------- はじめに
def overview() -> Fig:
    f = Fig(1054, 546, "ハーネス全体の動き（2 つの輪）", "案件のリポジトリでは、人が頼み、案件リードが次の作業を選び、チームが作り、検査とレビューを通り、人が承認する輪が、選んだ範囲ごとに回る。チームは選んだ範囲まで続けて進み、設計の承認・受入・本番の反映で人を待つ。不合格と差し戻しは直して戻る。人の指摘は汎用版への要望になり、汎用版で直して試験と承認を通し、今ある案件と次の案件へ配る。")
    f.band(0, 0, 1054, 352)
    f.band(0, 384, 1054, 126)
    f.text(236, 25, "案件を進める輪", 15, "b")
    f.text(350, 25, "案件のリポジトリで、選んだ範囲ごとに 1 周する", 12, "m")
    X4, bw = (236, 438, 640, 842), 168
    f.box(14, 40, 160, 78, "人が頼む", ["/pj で範囲を選ぶ", "「進めて」と打つ"], ["人"], True)
    f.box(X4[0], 40, bw, 78, "案件リードが選ぶ", ["案件の状態を読み", "次の作業を決める"], ["Claude"])
    f.box(X4[1], 40, bw, 78, "チームが作る", ["担当の AI が原本・", "文書・コードを書く"], ["Claude"])
    f.box(X4[2], 40, bw, 78, "検査とレビュー", ["道具で検査し", "別の AI が採点する"], ["GitHub Actions", "Claude"])
    f.box(X4[3], 40, bw, 78, "人が承認する", ["PR と成果物を", "読んで決める"], ["人", "GitHub"], True)
    f.line([(174, 79), (235, 79)])
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 79), (b - 1, 79)])
    # 直して戻る
    f.line([(926, 118), (926, 138), (522, 138), (522, 120)], dash=True)
    f.line([(724, 118), (724, 138)], dash=True, arrow=False)
    f.text(536, 155, "不合格・差し戻しは直す", 12, "m")
    # チームの順
    f.text(236, 172, "チームの順（選んだ範囲まで続けて進む）", 13, "b")
    T = [("PJ 管理", "/pm-team", "計画書・WBS", 84), ("マイグレーション", "/mig-team", "移行のある案件", 116), ("要件定義", "/req-team", "要件定義書", 86),
         ("設計", "/design-team", "設計書・テスト", 100), ("実装", "/build-loop", "コード・エビデンス", 112), ("インフラ", "/infra-team", "IaC・環境", 90)]
    x, y = 236, 184
    gaps = [14, 14, 14, 46, 46]
    gate = {3: "設計の承認", 4: "受入"}   # 人の承認で止まる所（箱の番号の後ろ）
    for i, (n, c, o, w) in enumerate(T):
        f.box(x, y, w, 64, n, [c, o])
        e = x + w
        if i < 5:
            ly = y + 32 + (6 if i in gate else 0)
            f.line([(e, ly), (e + gaps[i] - 1, ly)])
            if i in gate:
                f.icon("人", e + 12, y + 4, 22)
                f.text(e + 23, y + 80, gate[i], 12, "m", "middle")
            x = e + gaps[i]
        else:
            f.icon("人", e + 23, y + 4, 22)
            f.text(e + 34, y + 80, "本番の反映", 12, "m", "middle")
    # 戻りの道: 読める・動く形
    f.raw('<g class="bx" data-n="main"><rect class="box" x="236" y="284" width="774" height="54" rx="6"/>')
    f.text(252, 316, "承認した物が、読める・動く形になる", 14, "b")
    f.icon("GitHub", 492, 300)
    f.text(520, 316, "main・Pages", 12, "m")
    f.icon("文書", 608, 300)
    f.text(635, 316, "HTML・Excel・PowerPoint・Word", 12, "m")
    for i, n in enumerate(("Vercel", "Neon", "AWS")):
        f.icon(n, 846 + i * 26, 300)
    f.text(930, 316, "動く環境", 12, "m")
    f.raw("</g>")
    f.line([(1010, 79), (1034, 79), (1034, 311), (1011, 311)], r=20)
    f.line([(236, 311), (205, 311), (205, 79)], arrow=False, r=20)
    # 案件のリポジトリの重なり
    for d in (10, 5):
        f.raw(f'<rect class="box" x="{14+d}" y="{196-d}" width="150" height="120" rx="6"/>')
    f.box(14, 196, 150, 120, "案件", ["案件ごとに 1 組", "アプリ・インフラの", "リポジトリ"], ["GitHub"])
    f.line([(94, 186), (94, 119)])
    # 仕組みを育てる輪
    f.text(236, 408, "仕組みを育てる輪", 15, "b")
    f.text(366, 408, "汎用版のリポジトリで直し、全部の案件へ配る", 12, "m")
    f.line([(926, 338), (926, 419)])
    f.text(916, 373, "人の指摘・気づいた問題", 12, "", "end")
    f.box(X4[3], 420, bw, 76, "要望に上げる", ["/feedback-intake", "どの案件にも要る物"], ["Claude"])
    f.box(X4[2], 420, bw, 76, "汎用版を直す", ["担当・Skill・hooks・", "検査・様式"], ["Claude"])
    f.box(X4[1], 420, bw, 76, "試験と承認", ["試験に通った物を", "人がマージする"], ["GitHub Actions", "人"], True)
    f.box(X4[0], 420, bw, 76, "今と次の案件へ", ["/sync-projects", "/new-project"], ["GitHub"])
    for a, b in zip(X4[::-1], X4[::-1][1:]):
        f.line([(a, 458), (b + bw + 1, 458)])
    f.line([(236, 458), (89, 458), (89, 317)], r=20)
    f.text(100, 373, "直しと教訓が届く", 12)
    f.legend(534)
    return f


def scenes() -> Fig:
    f = Fig(1054, 540, "使う場面（どの入口から入るか）", "人が今したいことから入口を選ぶ。汎用版のリポジトリでは /new-project と /sync-projects、案件のリポジトリでは /pj・「進めて」・/doc-talk・/doc-import を使う。どの入口から入っても、検査を通り、PR で人が承認する。")
    f.band(0, 0, 1054, 112)
    f.band(0, 126, 1054, 380)
    f.text(14, 24, "汎用版のリポジトリで打つ", 14, "b")
    f.text(14, 151, "案件のリポジトリで打つ", 14, "b")
    f.box(14, 38, 190, 60, "案件をこれから作る", ["新規・既存の置き換え"], ["人"], size=13)
    f.box(244, 38, 230, 60, "/new-project", ["案件のリポジトリができる"], ["Claude"], size=15)
    f.box(524, 38, 170, 60, "汎用版を直した", ["今ある案件へ配る"], ["人"], size=13)
    f.box(734, 38, 230, 60, "/sync-projects", ["案件を選ぶと PR が届く"], ["Claude"], size=15)
    f.line([(204, 68), (243, 68)])
    f.line([(694, 68), (733, 68)])
    f.line([(359, 98), (359, 169)])
    f.text(370, 151, "できたら案件を開く", 12, "m")
    f.frame(8, 164, 202, 316)
    R = [(170, 118), (300, 50), (362, 50), (424, 50)]
    S = [("チームを動かす", ["始める・改訂する", "続きから・先に見せる"]), ("次の作業を任せる", []), ("文書を話して直す", []), ("届いた物を入れる", [])]
    for (y, h), (n, sub) in zip(R, S):
        f.box(14, y, 190, h, n, sub, ["人"], size=13)
        f.line([(204, y + h / 2), (243, y + h / 2)])
    # /pj は 1 つの入口で、5 つから選ぶ
    y, h = R[0]
    f.raw(f'<g class="bx" data-n="/pj"><rect class="box" x="244" y="{y}" width="376" height="{h}" rx="6"/>')
    f.icon("Claude", 253, y + 9)
    f.text(284, y + 26, "/pj", 15, "b")
    f.text(316, y + 26, "入口と、どこまで進めるかを選ぶ", 12, "m")
    for i, (a, b) in enumerate([("初回", "RFP から始める"), ("改訂", "変わった所を直す"), ("PoC", "画面を先に見せる"), ("続き", "止まった所から"), ("壁打ち", "文書を話して直す")]):
        cx, cy = 256 + (i % 2) * 180, y + 54 + (i // 2) * 24
        f.text(cx, cy, a, 13, "b")
        f.text(cx + 46, cy, b, 12, "m")
    f.raw("</g>")
    f.box(244, 300, 376, 50, "「進めて」", ["案件リードが状態を読んで、次の作業を選ぶ"], ["Claude"], size=15)
    f.box(244, 362, 376, 50, "/doc-talk", ["成果物を見ながら、1 件ずつ話して直す"], ["Claude"], size=15)
    f.box(244, 424, 376, 50, "/doc-import", ["直した文書・議事録・問合せの回答・WBS"], ["Claude"], size=15)
    # 束ねて、同じ出口へ
    for y, h in R[:]:
        f.line([(620, y + h / 2), (650, y + h / 2)], arrow=False)
    f.line([(650, 229), (650, 449)], arrow=False)
    f.line([(650, 229), (689, 229)])
    f.box(690, 194, 160, 70, "作る・直す", ["チームか道具が", "原本から作る"], ["Claude"])
    f.box(884, 194, 160, 70, "検査を通す", ["チームで作った物は", "別の AI も採点"], ["GitHub Actions", "Claude"])
    f.box(884, 326, 160, 70, "PR を出す", ["差分と、確かめた", "ことを書く"], ["GitHub"])
    f.box(690, 326, 160, 70, "人が承認する", ["読んで決め、", "マージする"], ["人"], True)
    f.line([(849, 98), (849, 146), (770, 146), (770, 193)])
    f.line([(850, 229), (883, 229)])
    f.line([(964, 264), (964, 325)])
    f.line([(884, 361), (851, 361)])
    f.line([(904, 194), (904, 176), (810, 176), (810, 192)], dash=True)
    f.text(914, 180, "不合格なら直す", 12, "m")
    f.line([(770, 326), (770, 266)], dash=True)
    f.text(780, 300, "差し戻し", 12, "m")
    f.line([(770, 396), (770, 494), (109, 494), (109, 481)])
    f.text(660, 489, "次にしたいことへ", 12, "m")
    f.text(790, 430, "どの入口から入っても、", 14, "b")
    f.text(790, 451, "検査と人の承認を通る", 14, "b")
    f.legend(529)
    return f


# ---------------------------------------------------------------- チームごとの頁
def migration() -> Fig:
    """芯: 現行のソースはリポジトリの外に置いたまま読み、根拠のある原本 2 つだけを案件に残す。"""
    f = Fig(1054, 516, "マイグレーションチームの流れ", "現行のソースは案件のリポジトリの外に置いたまま読む。担当が調査し、人がまとまりごとの方式を決め、解析と復元で現行資産一覧と現行仕様書を書く。ソースの写しと根拠の無い文は検査で止め、分からないことは問合せにして人が答える。検査を通った原本を、要件定義チームと設計チームが使う。")
    f.band(0, 0, 186, 358)
    f.band(198, 0, 856, 358)
    f.band(0, 390, 1054, 94)
    f.text(14, 25, "リポジトリの外", 15, "b")
    f.text(238, 25, "案件のリポジトリ", 15, "b")
    f.text(368, 25, "/mig-team が、調査・解析・復元の順に進める", 12, "m")
    X4, bw = (238, 438, 638, 838), 172
    f.box(14, 40, 158, 78, "現行のソース", ["手元のフォルダに", "置いたまま読む"], ["文書"])
    f.box(X4[0], 40, bw, 78, "調査する", ["legacy-analyst が", "方式の候補を出す"], ["Claude"])
    f.box(X4[1], 40, bw, 78, "方式を決める", ["まとまりごとに", "候補から選ぶ"], ["人"], True)
    f.frame(632, 34, 384, 90)
    f.box(X4[2], 40, bw, 78, "解析する", ["道具が数え、担当が", "業務の名前を付ける"], ["Python", "Claude"])
    f.box(X4[3], 40, bw, 78, "復元する", ["仕様を 1 文ずつ", "根拠を付けて書く"], ["Claude"])
    f.line([(172, 79), (237, 79)])
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 79), (b - 1, 79)])
    # 確かめる・答える
    f.line([(960, 118), (960, 175)])
    f.box(X4[3], 176, bw, 78, "検査する", ["ソースの写しと", "根拠の無い文を止める"], ["Python"])
    f.box(X4[2], 176, bw, 78, "問合せにする", ["根拠の無いことは", "推して書かない"], ["Claude"])
    f.box(X4[1], 176, bw, 78, "PR を読む", ["復元していない所と", "その理由を見る"], ["人", "GitHub"], True)
    f.box(14, 176, 158, 78, "人が答える", ["現行を知る人に", "PM が聞く"], ["人"], True)
    f.line([(X4[3], 215), (X4[2] + bw + 1, 215)])
    f.line([(X4[2], 215), (X4[1] + bw + 1, 215)])
    f.line([(X4[1], 215), (173, 215)])
    f.line([(93, 176), (93, 148), (824, 148), (824, 126)], dash=True)
    f.line([(524, 176), (524, 148)], dash=True, arrow=False)
    f.line([(890, 176), (890, 148), (824, 148)], dash=True, arrow=False)
    f.text(238, 141, "答えを入れて書き足す", 12, "m")
    f.text(534, 167, "差し戻し", 12, "m")
    f.text(898, 167, "不合格", 12, "m")
    # 残る物
    f.line([(924, 254), (924, 289)])
    f.raw('<g class="bx" data-n="残る物"><rect class="box" x="238" y="290" width="772" height="54" rx="6"/>')
    f.text(254, 322, "根拠つきの原本が 2 つ残る", 14, "b")
    f.icon("文書", 472, 306)
    f.text(500, 322, "現行資産一覧（DOC-R14）", 12, "m")
    f.icon("文書", 692, 306)
    f.text(720, 322, "現行仕様書（DOC-R05）", 12, "m")
    f.text(996, 322, "Excel・HTML", 12, "m", "end")
    f.raw("</g>")
    # 使うチーム
    f.text(14, 416, "使うチーム", 15, "b")
    f.box(238, 404, 372, 66, "要件定義チーム", ["/req-team が、新しい要件と移行計画書を書く"], ["Claude"])
    f.box(638, 404, 372, 66, "設計チーム", ["/design-team が、移行設計書とデータ移行の対応表を書く"], ["Claude"])
    f.line([(424, 344), (424, 403)])
    f.line([(824, 344), (824, 403)])
    f.legend(505)
    return f


def pj() -> Fig:
    """芯: 決めたことは 1 か所の原本に書き、客先向けと社内向けの文書はそこから作る。フェーズは人の承認で 1 つずつ閉じる。"""
    f = Fig(1054, 552, "PJ 管理チームの流れ", "PM が問いに答えて決めたことを、4 つの原本に 1 か所ずつ書く。道具が原本から文書を作り、社内の値が客先向けに出ていないかを検査する。客先と合意し、変わった値は原本で直す。フェーズの終わりごとに道具が完了の条件を確かめ、人が承認して基準を取り、次のフェーズへ進む。客先との合意は、要件定義の完了の条件になる。")
    f.band(0, 0, 1054, 346)
    f.band(0, 358, 1054, 150)
    f.text(14, 25, "決めたことを 1 か所に書き、文書はそこから作る", 15, "b")
    f.text(376, 25, "/pm-team", 12, "m")
    f.box(14, 40, 176, 78, "PM が決める", ["問いに 1 つずつ答え", "開発方式から決める"], ["人"], True)
    f.frame(236, 40, 246, 246)
    for i, (n, s) in enumerate([("取り決め", "使うツール・期限・合意の状態"), ("PJ 計画", "文書の置き場所・WBS"), ("関係者", "会議体・体制・参画者"), ("見積", "単金・予備費・利益率")]):
        f.box(246, 50 + i * 57, 226, 50, n, [s], ["文書"])
    f.box(14, 164, 176, 78, "原本に書く", ["担当の AI が、4 つの", "原本に分けて書く"], ["Claude"])
    f.line([(102, 118), (102, 163)])
    f.line([(190, 203), (235, 203)])
    f.box(528, 40, 190, 78, "文書を作る", ["render.py が原本から", "作る。手で書かない"], ["Python"])
    f.box(528, 164, 190, 78, "検査する", ["社内の値が客先向けに", "出ていたら止める"], ["Python"])
    f.box(782, 40, 236, 78, "客先向けの文書", ["PJ 計画書（DOC-P01）", "WBS（DOC-P02）"], ["文書"])
    f.box(782, 164, 236, 78, "社内向けの文書", ["PJ 運営ガイドライン（DOC-P19）", "見積内訳（DOC-P90）"], ["文書"])
    f.line([(482, 79), (527, 79)])
    f.line([(623, 118), (623, 163)])
    f.line([(718, 203), (781, 203)])
    f.line([(750, 203), (750, 79), (781, 79)])
    f.box(782, 274, 236, 60, "客先と合意する", ["相手と合意した日を残す"], ["人"], True)
    f.line([(1018, 79), (1036, 79), (1036, 304), (1019, 304)])
    f.line([(782, 304), (359, 304), (359, 288)], dash=True)
    f.text(500, 298, "変わった値は、原本で直す", 12, "m")
    # フェーズを閉じる
    f.text(14, 382, "フェーズを 1 つずつ閉じる", 15, "b")
    X4, bw = (14, 280, 547, 814), 200
    f.box(X4[0], 396, bw, 66, "フェーズを進める", ["各チームが、選んだ", "範囲まで続けて作る"], ["Claude"])
    f.box(X4[1], 396, bw, 66, "条件を確かめる", ["残る問合せ・課題・", "WBS を道具が数える"], ["Python"])
    f.box(X4[2], 396, bw, 66, "完了を承認する", ["会議体で決め、", "道具で記録する"], ["人"], True)
    f.box(X4[3], 396, bw, 66, "基準を取る", ["フェーズ完了台帳", "（DOC-P16）に残す"], ["文書"])
    f.line([(290, 286), (290, 326), (205, 326), (205, 395)])
    f.text(196, 339, "次のチームが原本を使う", 12, "m", "end")
    f.line([(900, 334), (900, 380), (380, 380), (380, 395)])
    f.text(560, 375, "合意は、要件定義の完了の条件", 12, "m")
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 429), (b - 1, 429)])
    f.line([(380, 462), (380, 481), (150, 481), (150, 463)], dash=True)
    f.text(180, 476, "満たさない条件を直す", 12, "m")
    f.line([(914, 462), (914, 499), (80, 499), (80, 463)])
    f.text(560, 494, "次のフェーズへ", 12, "m")
    f.legend(530)
    return f


def lead() -> Fig:
    """芯: 1 回に 1 作業。人を待つ物は受け箱に溜め、待つ間もほかの作業を先に進める。"""
    f = Fig(1054, 526, "案件リードの流れ", "人が頼むと、案件リードは案件の状態を読み、次の 1 作業を選び、権限の表で自分で進めてよいかを確かめ、チームを回し、結果を自分で確かめて記録し、次の作業へ戻る。人が決める物は受け箱に溜め、待つ間もほかの作業を先に進める。人がいない間は道具が 1 作業ずつ回し、時間と費用の上限で止める。チームは順に続けて進み、設計の承認・受入・本番の反映で人を待つ。")
    f.band(0, 0, 1054, 352)
    f.band(0, 370, 1054, 122)
    f.text(236, 25, "1 回に 1 作業を進める輪", 15, "b")
    f.text(420, 25, "人を待つ物は溜め、ほかの作業を先に進める", 12, "m")
    X4, bw = (236, 438, 640, 842), 168
    f.box(14, 40, 160, 78, "人が頼む", ["「進めて」と打つか", "席を離れて任せる"], ["人"], True)
    f.box(X4[0], 40, bw, 78, "状態を読む", ["問合せ・PR・CI・", "前回の続きを見る"], ["Python", "GitHub"])
    f.box(X4[1], 40, bw, 78, "1 作業を選ぶ", ["呼ぶ順の表で", "次の段を決める"], ["Claude"])
    f.box(X4[2], 40, bw, 78, "権限を確かめる", ["自分で進めるか", "人を待つかを見る"], ["Python"])
    f.box(X4[3], 40, bw, 78, "チームを回す", ["チームの手順で", "担当の AI を呼ぶ"], ["Claude"])
    f.line([(174, 79), (235, 79)])
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 79), (b - 1, 79)])
    # 人を待つ物
    f.box(X4[2], 176, bw, 78, "受け箱に入れる", ["聞きたいことと", "止まったことを書く"], ["Claude"])
    f.box(X4[1], 176, bw, 78, "人が答える", ["戻ったときか", "PR のコメントで"], ["人", "GitHub"], True)
    f.line([(744, 118), (744, 175)])
    f.text(754, 150, "人を待つ物", 12, "m")
    f.line([(690, 176), (690, 146), (522, 146), (522, 119)])
    f.text(532, 141, "ほかの作業を先に", 12, "m")
    f.line([(X4[2], 215), (X4[1] + bw + 1, 215)])
    f.line([(X4[1], 215), (320, 215), (320, 119)])
    f.text(330, 208, "答えを反映する", 12, "m")
    # 確かめて記録する
    f.box(X4[3], 176, bw, 78, "自分で確かめる", ["検査の出力と", "レビューを読む"], ["Claude"])
    f.line([(960, 118), (960, 175)])
    f.line([(890, 176), (890, 120)], dash=True)
    f.text(882, 167, "不合格", 12, "m", "end")
    f.raw('<g class="bx" data-n="記録する"><rect class="box" x="236" y="284" width="774" height="54" rx="6"/>')
    f.text(252, 316, "記録して、次の作業へ", 14, "b")
    f.icon("GitHub", 440, 300)
    f.text(468, 316, "作業ごとのドラフトの PR", 12, "m")
    f.icon("文書", 654, 300)
    f.text(681, 316, "判断の記録・受け箱・起動の記録（記録の PR）", 12, "m")
    f.raw("</g>")
    f.line([(926, 254), (926, 283)])
    f.line([(236, 311), (205, 311), (205, 79)], arrow=False, r=20)
    # 人がいない間
    f.box(14, 176, 160, 96, "人がいない間", ["lead_run.py が回し", "時間・費用・失敗の", "上限で止める"], ["Python"])
    f.line([(94, 118), (94, 175)])
    f.text(104, 150, "任せる", 12, "m")
    f.line([(174, 215), (205, 215)], arrow=False)
    # 呼ぶ順
    f.text(14, 394, "チームを呼ぶ順", 15, "b")
    f.text(130, 394, "選んだ範囲まで続けて進み、人の承認の 3 か所で待つ", 12, "m")
    x, y = 14, 406
    T = [("PJ 管理", "/pm-team", 96, ""), ("マイグレーション", "/mig-team", 120, ""), ("要件定義", "/req-team", 100, ""), ("設計", "/design-team", 110, "設計の承認"),
         ("環境の用意", "/env-setup", 104, ""), ("実装", "/build-loop", 100, "受入"), ("インフラ", "/infra-team", 104, "本番の反映")]
    for n, c, w, gate in T:
        f.box(x, y, w, 56, n, [c])
        x += w
        if c == "/mig-team":
            f.text(x - w / 2, y + 72, "移行のある案件だけ", 12, "m", "middle")
        if gate:
            f.icon("人", x + 23, y - 1)
            f.text(x + 34, y + 72, gate, 12, "m", "middle")
        if n != "インフラ":
            gap = 66 if gate else 22
            f.line([(x, y + 28 + (4 if gate else 0)), (x + gap - 1, y + 28 + (4 if gate else 0))])
            x += gap
    f.legend(514)
    return f


def req() -> Fig:
    """芯: 発注元の言葉を、つながったまま要件へ落とす。分からないことは推して埋めず、問合せの答えで直す。"""
    f = Fig(1054, 494, "要件定義チームの流れ", "RFP と議事録から、要望・業務要件・システム要件・計画の順に、ID でつないで書く。文書を作り、道具の検査と別の AI のレビューを通し、PM が PR を読んで問合せを送る。発注元の答えは決定の記録に起こし、変わった所だけを直す。道具が要件定義の欠けを確かめ、そろっていれば設計チームが続けて進む。")
    f.band(0, 0, 1054, 318)
    f.band(0, 336, 1054, 122)
    f.text(236, 25, "発注元の言葉を、つながったまま要件へ落とす", 15, "b")
    f.text(568, 25, "/req-team", 12, "m")
    X4, bw = (236, 438, 640, 842), 168
    f.box(14, 40, 160, 78, "受け取る物", ["RFP・議事録・", "発注元の様式"], ["文書"])
    f.frame(230, 34, 786, 90)
    f.box(X4[0], 40, bw, 78, "要望をそろえる", ["何を作るか・誰が", "関わるか・範囲"], ["Claude"])
    f.box(X4[1], 40, bw, 78, "業務要件", ["業務フローと", "業務のルール"], ["Claude"])
    f.box(X4[2], 40, bw, 78, "システム要件", ["機能・画面・データ", "構成と技術の案"], ["Claude"])
    f.box(X4[3], 40, bw, 78, "計画", ["WBS・見積・リスク", "テスト・移行・基盤"], ["Claude"])
    f.line([(174, 79), (229, 79)])
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 79), (b - 1, 79)])
    f.box(X4[3], 200, bw, 78, "文書にする", ["章ごとに図を付け、", "原本から作る"], ["Claude", "Python"])
    f.box(X4[2], 200, bw, 78, "検査とレビュー", ["道具で検査し", "別の AI が採点する"], ["Python", "Claude"])
    f.box(X4[1], 200, bw, 78, "PM が読む", ["PR と文書を読み、", "問合せを送る"], ["人", "GitHub"], True)
    f.box(14, 200, 160, 78, "発注元が答える", ["回答・議事録・", "直した文書"], ["人"], True)
    f.box(X4[0], 200, bw, 78, "決定に起こす", ["/doc-import で入れ、", "響く所を道具が出す"], ["Claude", "Python"])
    f.line([(950, 118), (950, 199)])
    f.line([(X4[3], 239), (X4[2] + bw + 1, 239)])
    f.line([(X4[2], 239), (X4[1] + bw + 1, 239)])
    f.line([(522, 278), (522, 300), (94, 300), (94, 279)])
    f.text(200, 295, "問合せ一覧", 12, "m")
    f.line([(174, 239), (235, 239)])
    f.line([(320, 200), (320, 126)], dash=True)
    f.text(330, 166, "変わった所だけ直す", 12, "m")
    f.line([(724, 200), (724, 126)], dash=True)
    f.text(734, 166, "不合格を直す", 12, "m")
    # 設計へ渡す
    f.text(14, 362, "設計へ渡す", 15, "b")
    f.box(236, 370, 370, 72, "要件定義書の一式", ["業務要件・システム要件・データモデル・問合せ一覧", "HTML・Excel・PowerPoint・Word"], ["文書"])
    f.box(X4[2], 370, bw, 72, "欠けを確かめる", ["道具が見て、足りな", "ければ止まる"], ["Python"])
    f.box(X4[3], 370, bw, 72, "設計チーム", ["/design-team が", "続けて進む"], ["Claude"])
    f.line([(680, 278), (680, 327), (560, 327), (560, 369)])
    f.line([(606, 406), (639, 406)])
    f.line([(808, 406), (841, 406)])
    f.legend(481)
    return f


def design() -> Fig:
    """芯: 要件を実装できる粒度まで落とし、抜けを道具で数え、人の承認で仕様を凍結する。"""
    f = Fig(1054, 494, "設計チームの流れ", "要件の原本がそろっていることを確かめて読み、方式と技術・データと構造・機能と画面・仕様とテストの順に落とす。道具が要件と設計の部品を突き合わせて抜けを数え、文書を作り、別の AI が採点する。粗い要件は推して埋めず、要件に戻して直す。人が承認すると仕様が凍結され、実装チームはその版だけを読む。")
    f.band(0, 0, 1054, 318)
    f.band(0, 336, 1054, 122)
    f.text(236, 25, "要件を、実装できる粒度まで落とす", 15, "b")
    f.text(494, 25, "/design-team", 12, "m")
    X4, bw = (236, 438, 640, 842), 168
    f.box(14, 40, 160, 78, "要件の原本", ["欠けが無いことを", "確かめてから読む"], ["文書"])
    f.frame(230, 34, 786, 90)
    f.box(X4[0], 40, bw, 78, "方式と技術", ["構成・技術の確定・", "インフラ設計"], ["Claude"])
    f.box(X4[1], 40, bw, 78, "データと構造", ["表・モジュール・", "外部とのつなぎ"], ["Claude"])
    f.box(X4[2], 40, bw, 78, "機能と画面", ["型ごとに 1 本書いて", "から残りを並べる"], ["Claude"])
    f.box(X4[3], 40, bw, 78, "仕様とテスト", ["受け入れのシナリオ", "と単体テスト仕様"], ["Claude"])
    f.line([(174, 79), (229, 79)])
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 79), (b - 1, 79)])
    f.box(X4[3], 200, bw, 78, "抜けを数える", ["design_trace.py が", "要件と突き合わせる"], ["Python", "Claude"])
    f.box(X4[2], 200, bw, 78, "文書にする", ["方式・基本・詳細の", "設計書と図"], ["Claude", "Python"])
    f.box(X4[1], 200, bw, 78, "レビューする", ["別の AI が、観点", "ごとに採点する"], ["Claude"])
    f.box(X4[0], 200, bw, 78, "設計を承認する", ["設計書と PR を読み", "凍結すると決める"], ["人", "GitHub"], True)
    f.box(14, 200, 160, 78, "要件を直す", ["粗い所は、推して", "埋めずに戻す"], ["Claude"])
    f.line([(960, 118), (960, 199)])
    for a, b in zip(X4[::-1], X4[::-1][1:]):
        f.line([(a, 239), (b + bw + 1, 239)])
    f.line([(890, 200), (890, 162), (623, 162), (623, 126)], dash=True)
    f.line([(522, 200), (522, 162), (623, 162)], dash=True, arrow=False)
    f.line([(360, 200), (360, 162), (522, 162)], dash=True, arrow=False)
    f.text(700, 157, "抜けを直す", 12, "m")
    f.text(532, 184, "不合格", 12, "m")
    f.text(370, 184, "差し戻し", 12, "m")
    f.line([(256, 124), (256, 162), (124, 162), (124, 199)], dash=True)
    f.line([(60, 200), (60, 119)])
    # 実装へ渡す
    f.text(14, 362, "実装へ渡す", 15, "b")
    f.box(X4[0], 370, bw, 72, "仕様を凍結する", ["spec-release が", "版のタグを打つ"], ["GitHub Actions"])
    f.box(X4[1], 370, 370, 72, "凍結した仕様（spec/vN）", ["受け入れのシナリオ・機能と画面の詳細・単体テスト仕様"], ["GitHub"])
    f.box(X4[3], 370, bw, 72, "実装チーム", ["/build-loop が", "この版だけを読む"], ["Claude"])
    f.line([(320, 278), (320, 369)])
    f.line([(404, 406), (437, 406)])
    f.line([(808, 406), (841, 406)])
    f.legend(481)
    return f


def build_team() -> Fig:
    """芯: テストを先に書いて確定し、内の輪（単体テスト）と外の輪（シナリオ）で 1 件ずつ通す。"""
    f = Fig(1054, 504, "実装チームの流れ（二重の輪）", "凍結した仕様から、テストを先に書いて落ちることを確かめ、期待値を確定する。内の輪で単体テストを 1 件ずつ通して整え、外の輪で受け入れのシナリオを 1 本ずつ通す。3 つの観点のレビューを通し、エビデンスを読んで人が受け入れる。仕様の誤りが疑われるときなどは止まって人を呼ぶ。デプロイ先を選んだときだけ、環境の用意を確かめ、人の承認の後に出す。")
    f.band(0, 0, 1054, 322)
    f.band(0, 340, 1054, 126)
    f.text(14, 25, "テストを先に確定し、1 件ずつ通す", 15, "b")
    f.text(272, 25, "/build-loop", 12, "m")
    X4, bw = (236, 438, 640, 842), 168
    f.box(14, 62, 160, 78, "凍結した仕様", ["シナリオと", "単体テスト仕様"], ["GitHub"])
    f.box(X4[0], 62, bw, 78, "テストを書く", ["落ちるのを見てから", "期待値を確定する"], ["Claude", "pytest"])
    f.frame(428, 54, 392, 130)
    f.box(X4[1], 62, bw, 78, "実装する", ["単体テストを", "1 件ずつ通す"], ["Claude"])
    f.box(X4[2], 62, bw, 78, "整える", ["全部通ったまま", "書き方を直す"], ["Claude", "pytest"])
    f.box(X4[3], 62, bw, 78, "シナリオが通る", ["受け入れの動きを", "確かめる"], ["pytest"])
    f.line([(174, 101), (235, 101)])
    f.line([(404, 101), (427, 101)])
    f.line([(606, 101), (639, 101)])
    f.line([(820, 101), (841, 101)])
    f.line([(724, 140), (724, 160), (522, 160), (522, 141)])
    f.text(536, 177, "内の輪: 次の単体テストへ", 12, "m")
    f.line([(926, 62), (926, 38), (470, 38), (470, 53)])
    f.text(620, 32, "外の輪: 残りのシナリオへ", 12, "m")
    f.box(X4[3], 226, bw, 78, "レビューする", ["仕様・安全・品質を", "別々の AI が採点"], ["Claude"])
    f.box(X4[2], 226, bw, 78, "エビデンス", ["要件とテストの", "対応・画面の写し"], ["Claude", "文書"])
    f.box(X4[1], 226, bw, 78, "受け入れる", ["エビデンスを読み、", "PR を承認する"], ["人", "GitHub"], True)
    f.line([(960, 140), (960, 225)])
    f.line([(X4[3], 265), (X4[2] + bw + 1, 265)])
    f.line([(X4[2], 265), (X4[1] + bw + 1, 265)])
    f.line([(890, 226), (890, 204), (624, 204), (624, 186)], dash=True)
    f.text(700, 219, "指摘を直す", 12, "m")
    # 止まって人を呼ぶ
    f.box(X4[0], 226, bw, 78, "止まって呼ぶ", ["仕様の誤り・周の上限", "確定した物の変更"], ["Claude"])
    f.box(14, 226, 160, 78, "人が決める", ["仕様を直すか、", "続けるか"], ["人"], True)
    f.line([(450, 184), (450, 204), (320, 204), (320, 225)])
    f.text(330, 219, "進めないとき", 12, "m")
    f.line([(236, 265), (175, 265)])
    f.line([(94, 226), (94, 142)], dash=True)
    f.text(104, 188, "設計で直す", 12, "m")
    # デプロイ
    f.text(14, 366, "先に見せる", 15, "b")
    f.box(14, 378, 390, 72, "PoC", ["/poc が、凍結の前に一部の画面だけを作って見せる"], ["Claude", "Vercel"])
    f.text(560, 366, "デプロイ先を選んだときだけ", 15, "b")
    f.box(X4[1], 378, bw, 72, "用意を確かめる", ["deploy_gate.py が", "環境の記録を見る"], ["Python"])
    f.box(X4[2], 378, bw, 72, "反映を承認する", ["人が起動し、環境", "ごとに承認する"], ["人", "GitHub Actions"], True)
    f.raw(f'<g class="bx" data-n="動く環境"><rect class="box" x="{X4[3]}" y="378" width="{bw}" height="72" rx="6"/>')
    f.text(926, 400, "動く環境", 14, "b", "middle")
    for i, n in enumerate(("Vercel", "Neon", "AWS")):
        f.icon(n, 851 + i * 26, 414)
    f.text(934, 430, "疎通まで見る", 12, "m")
    f.raw("</g>")
    f.line([(522, 304), (522, 377)])
    f.line([(606, 414), (639, 414)])
    f.line([(808, 414), (841, 414)])
    f.legend(489)
    return f


def build_loop_use() -> Fig:
    """芯: 範囲を書くと一覧が出て、人が答えてから作り始める。"""
    f = Fig(1054, 300, "ビルドループの使い方", "作る業務機能を書くと、作る予定の機能の一覧と、ほかの人の作業との重なりが出る。人がこれでよいかを決めると、作業の宣言を下書きの PR に出し、テスト・実装・レビュー・エビデンスの順に回す。足す・外すと答えると一覧を出し直す。最後に人が PR を読んで受け入れる。")
    f.band(0, 0, 1054, 262)
    f.text(14, 25, "作る物を見せてから、始める", 15, "b")
    X, bw, y = (14, 226, 438, 650, 862), 178, 92
    f.box(X[0], y, bw, 78, "範囲を書く", ["業務機能・番号・", "Issue のどれか"], ["人"])
    f.box(X[1], y, bw, 78, "一覧を出す", ["作る機能と、ほかの", "作業との重なり"], ["Python"])
    f.box(X[2], y, bw, 78, "これでよいか決める", ["答えるまで", "始まらない"], ["人"], True, 13)
    f.box(X[3], y, bw, 78, "作る", ["下書きの PR を出し、", "テストから回す"], ["Claude", "GitHub"])
    f.box(X[4], y, bw, 78, "受け入れる", ["証拠を読み、", "PR を承認する"], ["人", "GitHub"], True)
    for a, b in zip(X, X[1:]):
        f.line([(a + bw, y + 39), (b - 1, y + 39)])
    f.line([(527, y + 78), (527, 208), (315, 208), (315, y + 79)], dash=True)
    f.text(360, 228, "足す・外す", 12, "m")
    f.legend(286)
    return f


def infra() -> Fig:
    """芯: 値はアプリの設計から写し、反映は GitHub Actions だけが行う。人は plan の差分と本番の反映で決める。"""
    f = Fig(1054, 472, "インフラチームの流れ", "アプリのリポジトリのインフラ設計を写し、IaC を書き、GitHub Actions が plan を作り、別の AI が採点する。人が差分を読んでマージすると、PoC はそのまま反映され、AWS は本番の承認の後に反映される。疎通を確かめ、環境の記録をアプリのリポジトリに返すと、実装チームがデプロイできるようになる。")
    f.band(0, 0, 186, 436)
    f.band(198, 0, 856, 436)
    f.text(14, 25, "アプリの側", 15, "b")
    f.text(238, 25, "インフラのリポジトリ", 15, "b")
    f.text(400, 25, "/infra-team", 12, "m")
    X4, bw = (238, 438, 638, 838), 172
    f.box(14, 40, 158, 78, "インフラ設計", ["設計チームが", "書いた原本"], ["文書"])
    f.box(X4[0], 40, bw, 78, "設計を写す", ["値を新しく決めず", "出典を付ける"], ["Claude"])
    f.box(X4[1], 40, bw, 78, "IaC を書く", ["環境ごとに分け", "形を検査する"], ["Claude", "Terraform"])
    f.box(X4[2], 40, bw, 78, "差分を出す", ["infra-plan が PR に", "変わる所を書く"], ["GitHub Actions", "Terraform"])
    f.box(X4[3], 40, bw, 78, "レビューする", ["安全・費用・壊す変更", "設計との一致を見る"], ["Claude"])
    f.line([(172, 79), (237, 79)])
    for a, b in zip(X4, X4[1:]):
        f.line([(a + bw, 79), (b - 1, 79)])
    f.line([(890, 118), (890, 142), (524, 142), (524, 120)], dash=True)
    f.text(640, 159, "不合格を直す", 12, "m")
    f.line([(290, 118), (290, 142), (93, 142), (93, 120)], dash=True)
    f.text(238, 159, "無い値・違う値は設計で直す", 12, "m")
    # 決めて反映する
    f.box(X4[3], 200, bw, 78, "マージする", ["差分と採点を読み", "反映してよいか決める"], ["人", "GitHub"], True)
    f.box(X4[1], 200, bw, 78, "PoC に反映する", ["infra-apply が", "マージで動く"], ["Vercel", "Neon"])
    f.box(X4[2], 312, bw, 78, "本番を承認する", ["AWS は、承認まで", "反映されない"], ["人", "GitHub Actions"], True)
    f.box(X4[1], 312, bw, 78, "AWS に反映する", ["infra-apply が", "承認の後に動く"], ["AWS", "Terraform"])
    f.box(X4[0], 256, bw, 78, "疎通を確かめる", ["URL と応答を見て", "記録に残す"], ["Claude"])
    f.line([(960, 118), (960, 199)])
    f.line([(X4[3], 239), (X4[1] + bw + 1, 239)])
    f.text(690, 232, "PoC", 12, "m")
    f.line([(924, 278), (924, 351), (X4[2] + bw + 1, 351)])
    f.text(934, 318, "AWS", 12, "m")
    f.line([(X4[2], 351), (X4[1] + bw + 1, 351)])
    f.line([(X4[1], 239), (424, 239), (424, 295), (X4[0] + bw + 1, 295)])
    f.line([(X4[1], 351), (424, 351), (424, 295), (X4[0] + bw + 1, 295)])
    f.text(238, 420, "反映は GitHub Actions だけが行う。AI と人の手元は、差分を見るところまで", 14, "b")
    # アプリの側へ返す
    f.box(14, 256, 158, 78, "環境の記録", ["反映済みの環境を", "PR で返す"], ["GitHub"])
    f.box(14, 366, 158, 60, "実装チーム", ["デプロイに進める"], ["Claude"])
    f.line([(238, 295), (173, 295)])
    f.line([(93, 334), (93, 365)])
    f.legend(459)
    return f

# ---------------------------------------------------------------- 手引きの入口
TEAM_PAGES = (("guide-pj", "PJ 管理", "取り決め・計画・見積"), ("guide-migration", "マイグレーション", "移行のある案件だけ"), ("guide-req", "要件定義", "要件定義書一式"),
              ("guide-design", "設計", "設計書・テストの仕様"), ("guide-build", "実装", "コード・エビデンス"), ("guide-infra", "インフラ", "環境と反映"))
NEEDS = ((("次に何をするか", "知りたい"), "guide-lead", "案件リード"), (("止まった・", "エラーが出た"), "guide-ops", "同期・困ったとき"), (("PC を閉じて", "続けたい"), "guide-cloud", "クラウドで動かす"),
         (("成果物の列や形を", "知りたい"), "deliverable-specs", "成果物の形"), (("空の見本が", "ほしい"), "templates", "雛形集"), (("文の書き方を", "そろえたい"), "rules", "書き方の決まり"))
MAKER_PAGES = (("harness-design", "ハーネスの設計", "仕組みの全体を知る"), ("lessons", "知見集", "前の失敗を避ける"), ("backlog", "後でやること", "残りの作業を見る"), ("owner-decisions", "決定の一覧", "決めることを見る"))
ENTRY = ("どの頁から読むか", "初めて使う人は、はじめに、実行手順書、担当するチームの頁の順に読む。案件を回している人は、用事から頁を引き、読んだら作業に戻る。汎用版を直す人とオーナーの頁は分けてある。箱を押すとその頁が開く。")


def entry() -> Fig:
    """横長の図。読む道は 1 本で、入る所が人で違う。"""
    f = Fig(1054, 520, *ENTRY)
    f.band(0, 0, 1054, 412)
    f.band(0, 424, 1054, 96)
    # 上の道: 初めての人が読む順
    f.who(14, 34, 140, "初めて使う人", ["左から順に読む"])
    f.page("guide-start", 190, 38, 170, 76, "はじめに", ["仕組みと準備、", "案件の作り方"], size=16)
    f.page("runbook", 396, 38, 170, 76, "実行手順書", ["場面ごとに、", "打つ物と確かめる物"], size=16)
    f.frame(602, 12, 440, 128)
    f.text(822, 31, "担当するチームの頁", 14, "b", "middle")
    for i, (stem, name, sub) in enumerate(TEAM_PAGES):
        f.page(stem, 610 + (i % 3) * 143, 40 + (i // 3) * 49, 138, 43, name, [sub], size=13)
    f.line([(148, 76), (189, 76)])
    f.line([(360, 76), (395, 76)])
    f.line([(566, 76), (601, 76)])
    # 下の道: 回している人が、用事から引く
    f.line([(84, 122), (84, 193)])
    f.text(94, 163, "案件が動いたら", 12, "m")
    f.who(14, 200, 140, "案件を回している人", ["用事から頁を引く"])
    f.line([(160, 232), (822, 232), (822, 141)])
    f.line([(481, 232), (481, 115)])
    f.text(491, 184, "打つ物を", 13)
    f.text(491, 201, "知りたい", 13)
    f.text(832, 184, "担当の工程を", 13)
    f.text(832, 201, "詳しく知りたい", 13)
    for i, (need, stem, name) in enumerate(NEEDS):
        x = 190 + i * 143
        c = x + 14
        f.line([(c, 232), (c, 321)] if i < 5 else [(812, 232), (c, 232), (c, 321)])
        for k, t in enumerate(need):
            f.text(c + 9, 266 + k * 18, t, 13)
        f.page(stem, x, 322, 134, 44, name, size=14, why="".join(need))
        f.line([(x + 67, 366), (x + 67, 390)], arrow=False)
    f.line([(190 + 5 * 143 + 67, 390), (84, 390), (84, 284)])
    f.text(94, 338, "読んだら", 12, "m")
    f.text(94, 355, "作業に戻る", 12, "m")
    # 汎用版の側
    f.who(14, 432, 140, "汎用版を直す人", ["とオーナー"])
    f.line([(148, 472), (189, 472)])
    for i, (stem, name, sub) in enumerate(MAKER_PAGES):
        f.page(stem, 190 + i * 215, 442, 205, 60, name, [sub], size=14)
    return f


def entry_narrow() -> Fig:
    """同じ中身を縦に組んだ図。狭い画面で、箱が指で押せる大きさになる。"""
    f = Fig(350, 1010, *ENTRY)
    f.band(0, 0, 350, 340)
    f.icon("人", 12, 10, 24)
    f.text(44, 28, "初めて使う人", 15, "b")
    f.text(150, 28, "上から順に読む", 12, "m")
    f.page("guide-start", 12, 44, 326, 52, "はじめに", ["仕組みと準備、案件の作り方"], size=15)
    f.line([(175, 96), (175, 113)])
    f.page("runbook", 12, 114, 326, 52, "実行手順書", ["場面ごとに、打つ物と確かめる物"], size=15)
    f.line([(175, 166), (175, 189)])
    f.text(12, 184, "担当するチームの頁", 13, "b")
    for i, (stem, name, sub) in enumerate(TEAM_PAGES):
        f.page(stem, 12 + (i % 2) * 166, 192 + (i // 2) * 48, 160, 44, name, [sub], size=13)
    f.band(0, 350, 350, 470)
    f.icon("人", 12, 360, 24)
    f.text(44, 378, "案件を回している人", 15, "b")
    f.text(196, 378, "用事から頁を引く", 12, "m")
    rows = ((("打つ物を", "知りたい"), "runbook", "実行手順書"), *NEEDS)
    for i, (need, stem, name) in enumerate(rows):
        y = 394 + i * 52
        for k, t in enumerate(need):
            f.text(12, y + 20 + k * 17, t, 13)
        f.line([(126, y + 23), (161, y + 23)])
        f.page(stem, 162, y, 176, 46, name, size=14, why="".join(need))
    f.text(12, 783, "読んだら作業に戻る。", 12, "m")
    f.text(12, 801, "担当の工程は、上のチームの頁で詳しく分かる。", 12, "m")
    f.band(0, 830, 350, 180)
    f.icon("人", 12, 842, 24)
    f.text(44, 860, "汎用版を直す人・オーナー", 15, "b")
    for i, (stem, name, sub) in enumerate(MAKER_PAGES):
        f.page(stem, 12 + (i % 2) * 166, 880 + (i // 2) * 60, 160, 54, name, [sub], size=13)
    return f


CLOUD_MAP = ("クラウドで運営するときの、端末・クラウド・GitHub の役目",
             "人は PC かスマホから、クラウドの統括に頼み、答える。統括・担当・案件のセッション・毎時の見張りはクラウドの Claude Code で動き、PC を閉じても続く。"
             "作った物は GitHub に PR で出し、CI の結果を見て直す。汎用版は CI の合格で main に入る。案件は、CI の合格のほかに人の承認が要る。"
             "PC でしかできない確かめは、PC を開いたときに行い、結果を push する。")
CLOUD_DAY = ("クラウドで運営する 1 日の流れ",
             "朝に状況を聞き、決めてほしいことに答え、作業を頼む。日中は担当が作り、汎用版の PR は CI の合格の後に統括がマージする。"
             "案件の作業は、案件のセッションに依頼文を貼って頼み、できた PR を人が承認する。閉じる前に push を頼む。夜は毎時の見張りが続け、次の朝に状況として届く。")


def cloud_map() -> Fig:
    """クラウドで動かす: 端末・クラウド・GitHub の役目。"""
    f = Fig(1054, 500, *CLOUD_MAP)
    f.band(8, 8, 226, 420)
    f.text(121, 32, "人の端末", 14, "b", "middle")
    f.band(300, 8, 470, 420)
    f.text(535, 32, "クラウド（Claude Code。PC を閉じても続く）", 14, "b", "middle")
    f.band(836, 8, 210, 420)
    f.icon("GitHub", 892, 15, 24)
    f.text(924, 32, "GitHub", 14, "b")
    f.box(22, 52, 198, 78, "① PC のアプリ", ["環境を作る・頼む", "答える・マージを許す"], human=True)
    f.box(22, 166, 198, 62, "② スマホのアプリ", ["様子を見る・短い指示"], human=True)
    f.box(22, 334, 198, 78, "⑥ PC での確かめ", ["本物の Office での見た目など", "開いたときにまとめて"], human=True)
    f.box(316, 52, 206, 78, "③ 統括", ["作業を分ける・結果を確かめる", "リポジトリは複数"], ["端末"])
    f.box(570, 52, 184, 78, "担当", ["統括が起こす", "何人かで並べて作る"], ["端末"])
    f.box(316, 206, 438, 78, "④ 案件のセッション", ["案件のリポジトリ 1 本だけで始める", "守りの hook が効くのは、ここだけ"], ["端末"])
    f.box(316, 334, 438, 78, "⑤ 毎時の見張り", ["PR と CI を読んで、記録を残す", "GitHub のほかへは、つながせない"], ["端末"])
    f.box(850, 52, 182, 78, "汎用版", ["PR と CI の合格で", "main に入る"])
    f.box(850, 206, 182, 78, "案件", ["CI の合格と、人の承認で", "main に入る"], human=True)
    f.box(850, 334, 182, 78, "統括の記録", ["非公開のリポジトリ", "決まり・台帳・記憶"])
    f.line([(220, 80), (316, 80)])
    f.text(267, 72, "頼む", 12, "m", "middle")
    f.line([(316, 108), (220, 108)])
    f.text(267, 126, "報告", 12, "m", "middle")
    f.line([(220, 197), (268, 197), (268, 160), (356, 160), (356, 130)])
    f.text(276, 180, "短い指示", 12, "m")
    f.line([(522, 91), (570, 91)])
    f.line([(470, 130), (470, 206)])
    f.text(480, 173, "依頼文を、人が貼って始める", 12, "m")
    f.line([(754, 80), (850, 80)])
    f.text(802, 72, "PR", 12, "m", "middle")
    f.line([(850, 108), (754, 108)], dash=True)
    f.text(802, 126, "直す", 12, "m", "middle")
    f.line([(754, 234), (850, 234)])
    f.text(802, 226, "PR", 12, "m", "middle")
    f.line([(850, 262), (754, 262)], dash=True)
    f.text(802, 280, "直す", 12, "m", "middle")
    f.line([(754, 373), (850, 373)])
    f.text(802, 365, "記録", 12, "m", "middle")
    f.line([(121, 412), (121, 452), (941, 452), (941, 412)])
    f.text(535, 446, "結果を push", 12, "m", "middle")
    f.legend(486)
    return f


def cloud_map_narrow() -> Fig:
    """同じ中身を縦に組んだ図。"""
    f = Fig(350, 996, *CLOUD_MAP)
    f.band(0, 0, 350, 232)
    f.text(12, 24, "人の端末", 14, "b")
    f.box(12, 36, 326, 60, "① PC のアプリ", ["環境を作る・頼む・答える・マージを許す"], human=True)
    f.box(12, 104, 326, 52, "② スマホのアプリ", ["様子を見る・短い指示"], human=True)
    f.box(12, 164, 326, 60, "⑥ PC での確かめ", ["本物の Office での見た目など。結果を push"], human=True)
    f.line([(80, 232), (80, 270)])
    f.text(90, 256, "頼む", 12, "m")
    f.line([(230, 270), (230, 232)])
    f.text(240, 256, "報告", 12, "m")
    f.band(0, 270, 350, 372)
    f.text(12, 294, "クラウド（Claude Code。PC を閉じても続く）", 13, "b")
    f.box(12, 308, 326, 66, "③ 統括", ["作業を分ける・結果を確かめる", "リポジトリは複数"], ["端末"])
    f.line([(175, 374), (175, 394)])
    f.box(12, 394, 326, 52, "担当", ["統括が起こす。何人かで並べて作る"], ["端末"])
    f.text(12, 470, "④ は、統括の依頼文を人が貼って始める", 12, "m")
    f.box(12, 480, 326, 66, "④ 案件のセッション", ["案件のリポジトリ 1 本だけで始める", "守りの hook が効くのは、ここだけ"], ["端末"])
    f.box(12, 562, 326, 66, "⑤ 毎時の見張り", ["PR と CI を読んで、記録を残す", "GitHub のほかへは、つながせない"], ["端末"])
    f.line([(80, 642), (80, 680)])
    f.text(90, 666, "PR・記録", 12, "m")
    f.line([(230, 680), (230, 642)], dash=True)
    f.text(240, 666, "CI の結果で直す", 12, "m")
    f.band(0, 680, 350, 276)
    f.icon("GitHub", 12, 690, 24)
    f.text(44, 708, "GitHub", 14, "b")
    f.box(12, 724, 326, 62, "汎用版", ["PR と CI の合格で、main に入る"])
    f.box(12, 800, 326, 62, "案件", ["CI の合格と、人の承認で、main に入る"], human=True)
    f.box(12, 876, 326, 66, "統括の記録", ["非公開のリポジトリ", "決まり・台帳・記憶"])
    f.legend(980, 8)
    return f


def cloud_day() -> Fig:
    """クラウドで動かす: 1 日の流れ。"""
    f = Fig(1054, 500, *CLOUD_DAY)
    for y, h, name in ((40, 92, "人"), (144, 88, "案件"), (244, 104, "統括と担当"), (360, 88, "見張り")):
        f.band(8, y, 1038, h)
        f.text(58, y + h / 2 + 5, name, 13, "b", "middle")
    for x, t in ((230, "朝"), (640, "日中"), (950, "夜")):
        f.text(x, 28, t, 14, "b", "middle")
    f.box(116, 54, 104, 64, "1 聞く", ["今の状況"], human=True)
    f.box(236, 54, 104, 64, "2 答える", ["番号で選ぶ"], human=True)
    f.box(356, 54, 104, 64, "3 頼む", ["次の作業"], human=True)
    f.box(484, 54, 116, 64, "4 見る", ["スマホで様子を"], human=True)
    f.box(616, 54, 116, 64, "5 案件を頼む", ["依頼文を貼る"], human=True)
    f.box(748, 54, 126, 64, "6 案件を承認", ["PR を読んで決める"], human=True)
    f.box(890, 54, 140, 64, "7 閉じる前", ["全部の push を頼む"], human=True)
    f.box(616, 158, 116, 60, "作る", ["push して PR"])
    f.box(116, 264, 104, 64, "まとめる", ["1 枚に"])
    f.box(356, 264, 104, 64, "分ける", ["担当へ"])
    f.box(484, 264, 116, 64, "作る", ["push して PR"])
    f.box(656, 264, 190, 64, "汎用版の PR をマージ", ["CI の合格の後"])
    f.box(890, 264, 140, 64, "記録を残す", ["再開の手順を書く"])
    f.box(116, 374, 914, 60, "毎時、PR と CI を読んで記録を残す", ["PC を閉じても、夜も続く"])
    f.line([(150, 118), (150, 264)])
    f.line([(220, 296), (288, 296), (288, 118)])
    f.line([(340, 86), (356, 86)])
    f.line([(408, 118), (408, 264)])
    f.line([(460, 296), (484, 296)])
    f.line([(542, 264), (542, 118)])
    f.line([(600, 284), (656, 284)])
    f.line([(656, 310), (600, 310)], dash=True)
    f.line([(674, 118), (674, 158)])
    f.line([(732, 188), (811, 188), (811, 118)])
    f.line([(960, 118), (960, 264)])
    f.line([(168, 374), (168, 328)])
    f.legend(486)
    return f


def cloud_day_narrow() -> Fig:
    """同じ中身を縦に組んだ図。上から下へ時間が進む。"""
    f = Fig(350, 950, *CLOUD_DAY)
    f.text(94, 20, "人", 13, "b", "middle")
    f.text(256, 20, "クラウド", 13, "b", "middle")
    for y, h, name in ((30, 232, "朝"), (272, 420, "日中"), (702, 200, "夜")):
        f.band(0, y, 350, h)
        f.text(8, y + 20, name, 13, "b")
    human = ((60, "1 聞く", "今の状況"), (128, "2 答える", "番号で選ぶ"), (196, "3 頼む", "次の作業"),
             (370, "4 見る", "スマホで様子を"), (502, "5 案件を頼む", "依頼文を貼る"), (622, "6 案件を承認", "PR を読んで決める"),
             (730, "7 閉じる前", "全部の push を頼む"))
    cloud = ((60, "まとめる", "1 枚に"), (302, "担当が作る", "push して PR"), (434, "汎用版の PR をマージ", "CI の合格の後"),
             (502, "案件のセッション", "作って PR を出す"), (730, "記録を残す", "再開の手順を書く"))
    for y, n, s in human:
        f.box(20, y, 148, 52, n, [s], human=True)
    for y, n, s in cloud:
        f.box(188, y, 152, 52, n, [s], size=13)
    f.box(20, 832, 320, 56, "毎時の見張り", ["PR と CI を読んで、記録を残す"])
    f.line([(168, 76), (188, 76)])
    f.line([(188, 98), (176, 98), (176, 142), (168, 142)])
    f.line([(94, 180), (94, 196)])
    f.line([(94, 248), (94, 328), (188, 328)])
    f.line([(264, 354), (264, 434)])
    f.line([(264, 396), (168, 396)])
    f.line([(168, 528), (188, 528)])
    f.line([(264, 554), (264, 648), (168, 648)])
    f.line([(168, 756), (188, 756)])
    f.text(20, 812, "PC を閉じても、見張りが続く", 13, "b")
    f.legend(934, 8)
    return f


FIGS = {
    "harness-overview": overview,
    "harness-scenes": scenes,
    "team-pj": pj,
    "team-migration": migration,
    "team-req": req,
    "team-design": design,
    "build-loop-use": build_loop_use,
    "team-build": build_team,
    "team-infra": infra,
    "team-lead": lead,
    "guide-cloud-map": cloud_map,
    "guide-cloud-map-narrow": cloud_map_narrow,
    "guide-cloud-day": cloud_day,
    "guide-cloud-day-narrow": cloud_day_narrow,
    "guide-entry": entry,
    "guide-entry-narrow": entry_narrow,
}


def build() -> dict[str, str]:
    return {name: draw().svg() for name, draw in FIGS.items()}


# ---------------------------------------------------------------- 検査
WIDTHS = (   # 字体で幅が違うので、2 通りの見積もりのどちらでも重ならないことを見る（字の大きさに対する幅）
    {"記号": .6, "小": .63, "大": .77, "数": .75, " ": .33},    # BIZ UDPGothic（約物が狭く、英数が広い）
    {"記号": 1.0, "小": .56, "大": .66, "数": .59, " ": .23},   # Noto Sans JP（約物が全角、英数が狭い）
)


def text_width(t: str, size: float, table: dict) -> float:
    def one(c: str) -> float:
        if c in "・、。「」（）":
            return table["記号"]
        if c in "/-._()+":
            return .5
        return 1.0 if ord(c) > 0x7f else table["数"] if c.isdigit() else table["大"] if c.isupper() else table["小"] if c.isalpha() else table[" "]
    return sum(map(one, t)) * size


def _num(el, *keys) -> list[float]:
    return [float(el.get(k, 0)) for k in keys]


def _hit(a, b, pad=0.0) -> bool:
    """2 つの四角 (左, 上, 右, 下) が pad より深く重なるか。"""
    return a[0] < b[2] - pad and b[0] < a[2] - pad and a[1] < b[3] - pad and b[1] < a[3] - pad


def _points(d: str) -> list[tuple[float, float]]:
    """線を 2 刻みの点にする（丸めた角は、角の点を通ると見る）。"""
    n = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", d)]
    pts, out = list(zip(n[::2], n[1::2])), []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        k = max(1, int((abs(bx - ax) + abs(by - ay)) // 2))
        out += [(ax + (bx - ax) * i / k, ay + (by - ay) * i / k) for i in range(k + 1)]
    return out[2:-2]


def problems(svg: str) -> list[str]:
    """図の崩れ: 図の外・箱からのはみ出し・字と字・箱と箱・アイコンと字・線と字・線と箱の重なり。"""
    out: list[str] = []
    for table in WIDTHS:
        for p in _problems(ET.fromstring(svg), table):
            if p not in out:
                out.append(p)
    return out


def _problems(root, table) -> list[str]:
    def tag(el):
        return el.tag.rsplit("}", 1)[-1]

    texts, boxes, icons, lines, out = [], [], [], [], []

    def rect(el):
        x, y, w, h = _num(el, "x", "y", "width", "height")
        return x, y, x + w, y + h

    def walk(el, owner):
        for c in el:
            t, cls = tag(c), c.get("class", "")
            if t == "a":
                walk(c, owner)
            elif t == "g" and cls == "bx":
                r = next(k for k in c if tag(k) == "rect")
                boxes.append((c.get("data-n"), rect(r)))
                walk(c, boxes[-1])
            elif t == "g" and c.get("transform"):
                x, y, k = map(float, re.findall(r"-?\d+(?:\.\d+)?", c.get("transform")))
                icons.append((x, y, x + 24 * k, y + 24 * k))
            elif t == "g":
                icons.append(rect(next(k for k in c if tag(k) == "rect")))
            elif t == "text":
                (x, y, size), s = _num(c, "x", "y", "font-size"), c.text or ""
                w = text_width(s, size, table)
                left = x - {"start": 0, "middle": w / 2, "end": w}[c.get("text-anchor", "start")]
                texts.append((s, (left, y - size * .82, left + w, y + size * .16), owner))
            elif t == "path" and "l" in cls.split():
                lines.append(_points(c.get("d")))
    walk(root, None)
    width, height = map(float, root.get("viewBox").split()[2:])
    for i, (s, b, owner) in enumerate(texts):
        if owner and (b[0] < owner[1][0] + 1.5 or b[2] > owner[1][2] - 1.5 or b[1] < owner[1][1] or b[3] > owner[1][3]):
            out.append(f"「{s}」が箱からはみ出す（{owner[0]}）")
        if b[0] < 0 or b[2] > width or b[1] < 0 or b[3] > height:
            out.append(f"「{s}」が図の外に出る")
        out += [f"字が重なる: 「{s}」と「{o}」" for o, q, _ in texts[i + 1:] if _hit(b, q, .5)]
        out += [f"アイコンと字が重なる: 「{s}」" for q in icons if _hit(b, q, .5)]
        out += [f"字が、ほかの箱に重なる: 「{s}」と「{n}」" for n, q in boxes if not (owner and owner[1] == q) and _hit(b, q, .5)]
        out += [f"線が字の上を通る: 「{s}」" for ln in lines if any(b[0] - 2 < x < b[2] + 2 and b[1] < y < b[3] for x, y in ln)]
    for i, (n, b) in enumerate(boxes):
        out += [f"箱が重なる: 「{n}」と「{o}」" for o, q in boxes[i + 1:] if _hit(b, q, 1)]
        out += [f"線が箱の中を通る: 「{n}」" for ln in lines if any(b[0] + 2 < x < b[2] - 2 and b[1] + 2 < y < b[3] - 2 for x, y in ln)]
    return out


def unknown_names(svg: str) -> list[str]:
    """図に書いた入口（/名前）・担当と workflow（英小文字とハイフン）・道具（名前.py）のうち、配る物にも汎用版にも無いもの。"""
    def stems(*globs: str) -> set[str]:
        return {p.name if p.is_dir() else p.stem for g in globs for p in ROOT.glob(g)}

    skills = stems(".claude/skills/*", "payload*/.claude/skills/*")
    others = skills | stems("payload*/.claude/agents/*.md", "payload*/.github/workflows/*.yml")
    tools = {p.name for g in ("payload*/tools/*.py", "payload*/.claude/hooks/*.py", "bin/*.py") for p in ROOT.glob(g)}
    words = "\n".join(el.text or "" for el in ET.fromstring(svg).iter() if el.tag.endswith("}text"))
    found = [(m, m[1:] in skills) for m in re.findall(r"(?<![\w/])/[a-z][a-z-]+", words)]
    found += [(m, m in others) for m in re.findall(r"(?<![\w/.-])[a-z]+(?:-[a-z]+)+(?![\w./-])", words)]
    found += [(m, m in tools) for m in re.findall(r"\b[a-z_]+\.py\b", words)]
    return [m for m, ok in dict(found).items() if not ok]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="手引きの図を描く")
    ap.add_argument("--check", action="store_true", help="書かずに、図が台本の出力と同じか・重なり・実物に無い名前を見る")
    ap.add_argument("--out", type=pathlib.Path, default=OUT, help="図の置き場（既定 docs/img）")
    a = ap.parse_args(argv)
    bad = 0
    for name, svg in build().items():
        path = a.out / f"{name}.svg"
        notes = problems(svg) + [f"実物に無い名前: {n}" for n in unknown_names(svg)]
        if a.check and (not path.is_file() or path.read_text(encoding="utf-8") != svg):
            notes.append("台本の出力と違う（uv run python bin/guide_figs.py で作り直す）")
        for n in notes:
            print(f"{name}: {n}")
        bad += len(notes)
        if not a.check:
            path.write_text(svg, encoding="utf-8")
    print(f"図 {len(FIGS)} 枚・指摘 {bad} 件")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
