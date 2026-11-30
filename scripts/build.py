#!/usr/bin/env python3
"""プロフィールのガラス絵を描く。標準ライブラリだけで動く。

自分のコミットを全リポジトリ(非公開を含む)から数え、集計値だけを使って
assets/glass-dark.svg と assets/glass-light.svg を書き出す。
リポジトリ名・コミットメッセージ・コードは、どこにも保存しない。

    STATS_TOKEN=<トークン> python scripts/build.py
    python scripts/build.py --stats stats.json      手元の集計値で描く(API を呼ばない)
    python scripts/build.py --dump-stats stats.json 集計値を保存する(確認用。コミットしないこと)

絵の読み方
  ランプ      言語の割合(笠の12枚の色の配分)。直近14日にコミットがあれば灯る
  吊りガラス  曜日ごとの量(月〜日)
  欄間        時間帯(0時〜24時)
  開き窓      日ごとのコミット(直近52週。1枚が13週、上から下へ週、横が日〜土)
  脇窓        月ごとの量(直近36か月。左が前半、右が後半、上から下へ)
  下段        累計 / 一日の本数ごとの日数 / 年ごと / リポジトリごと(多い順)
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGIN = os.environ.get("PROFILE_LOGIN") or os.environ.get("GITHUB_REPOSITORY_OWNER") or "if-milktea"
JST = dt.timezone(dt.timedelta(hours=9))
W, H = 840, 716
SERIF = "Georgia,'Times New Roman','Hiragino Mincho ProN','Yu Mincho',serif"

# 配色: 琥珀・蜂蜜・深緑・えんじ・苔の5色だけ
AMBER, HONEY, GREEN, BORDEAUX, MOSS, OPAL = "#c4873a", "#d8b676", "#2b6654", "#8a3038", "#5d6b3a", "#e6d2a6"
LEAD = "#0c0806"
LIT = [0, .34, .5, .66, .82]  # 灯り具合 0-4 の明るさ。上限を抑えて白飛びさせない


# ───────────────────────── 集計 ─────────────────────────

def api(path, token):
    req = urllib.request.Request("https://api.github.com" + path)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("User-Agent", "glass-profile")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pages(path, token):
    """全ページをたどる。空のリポジトリなど、読めないものは飛ばす。"""
    page, sep = 1, "&" if "?" in path else "?"
    while True:
        try:
            chunk = api(f"{path}{sep}per_page=100&page={page}", token)
        except urllib.error.HTTPError as e:
            if e.code in (404, 409, 451):
                return
            raise
        yield from chunk
        if len(chunk) < 100:
            return
        page += 1


def collect(token):
    days, hours, wdays = collections.Counter(), [0] * 24, [0] * 7
    langs, per_repo, seen = collections.Counter(), [], set()
    for repo in pages("/user/repos?affiliation=owner,collaborator,organization_member", token):
        if repo["fork"]:
            continue
        full, n = repo["full_name"], 0
        for c in pages(f"/repos/{full}/commits?author={LOGIN}", token):
            if c["sha"] in seen:
                continue
            seen.add(c["sha"])
            t = dt.datetime.fromisoformat(c["commit"]["author"]["date"].replace("Z", "+00:00")).astimezone(JST)
            days[t.date().isoformat()] += 1
            hours[t.hour] += 1
            wdays[t.weekday()] += 1  # 0=月
            n += 1
        if n:
            per_repo.append(n)
            for name, size in api(f"/repos/{full}/languages", token).items():
                langs[name] += size
    if not seen:
        sys.exit("コミットが1件も見つかりませんでした。トークンの権限を確認してください。")
    return {"total": len(seen), "days": dict(sorted(days.items())), "hours": hours, "weekdays": wdays,
            "languages": dict(langs.most_common()), "repo_commits": sorted(per_repo, reverse=True)}


# ───────────────────────── 小道具 ─────────────────────────

def mix(a, b, t):
    pa, pb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def f1(v):
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def quartile_levels(values):
    """0 は 0、それ以外は四分位で 1-4。まばらなデータ向け。"""
    nz = sorted(v for v in values if v)
    if not nz:
        return [0] * len(values)
    cut = [nz[int(len(nz) * q)] for q in (.25, .5, .75)]
    return [0 if not v else 1 + sum(v > c for c in cut) for v in values]


def spread_levels(values):
    """最小〜最大の幅で 0-4。どこにも値がある分布で、山と谷を見せたいとき用。"""
    lo, hi = min(values), max(values)
    return [round(4 * (v - lo) / ((hi - lo) or 1)) for v in values]


class Theme:
    def __init__(self, name):
        self.name, self.dark = name, name == "dark"
        self.ink = "#cdb27a" if self.dark else "#6e5226"   # 文字(主)
        self.sub = "#8d7a57"                               # 文字(従)
        self.gap = mix("#120d0a", OPAL, 0.07) if self.dark else "#e9e4d8"

    def glass(self, hue, lvl):
        """ダークは内側から灯る夜のガラス、ライトは外光が透ける昼のガラス。"""
        t = LIT[lvl or 0]
        if self.dark:
            return mix("#120d0a", hue, 0.15 + 0.85 * t)
        return mix("#f3efe6", hue, 0.12 if not lvl else 0.38 + 0.62 * t)


DEFS = """
<filter id="glass" color-interpolation-filters="sRGB">
<feTurbulence type="fractalNoise" baseFrequency="0.045" numOctaves="3" seed="4" result="n"/>
<feColorMatrix in="n" type="matrix" values=".6 .6 0 0 -.1 .6 .6 0 0 -.1 .6 .6 0 0 -.1 0 0 0 0 1" result="g"/>
<feComposite in="SourceGraphic" in2="g" operator="arithmetic" k1="0.9" k2="0.58" k3="0" k4="0" result="m"/>
<feComposite in="m" in2="SourceGraphic" operator="in"/></filter>
<filter id="bloom" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="3.5"/></filter>
<filter id="halo" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="9"/></filter>
<filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>
<linearGradient id="brass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f1d79a"/><stop offset=".45" stop-color="#b08a4a"/><stop offset="1" stop-color="#6e5226"/></linearGradient>
<linearGradient id="stem" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#5a421c"/><stop offset=".35" stop-color="#f1d79a"/><stop offset="1" stop-color="#5a421c"/></linearGradient>
<linearGradient id="tube" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6e5226"/><stop offset=".35" stop-color="#d9bd80"/><stop offset="1" stop-color="#4f3a18"/></linearGradient>
<linearGradient id="shade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000" stop-opacity=".6"/><stop offset=".45" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".65"/></linearGradient>
<radialGradient id="lg"><stop offset="0" stop-color="#ffbe6a" stop-opacity=".3"/><stop offset=".45" stop-color="#ff9d45" stop-opacity=".14"/><stop offset="1" stop-color="#ff9d45" stop-opacity="0"/></radialGradient>
"""
STYLE = ("@keyframes sw{0%,100%{transform:rotate(-1.2deg)}50%{transform:rotate(1.2deg)}}"
         ".sw{animation:sw 9s ease-in-out infinite}")


def leaded(pieces):
    """[(path d, 色)] をガラス片として描き、上から鉛線(黒 + 真鍮の細い光)をかける。"""
    fills = "".join(f'<path d="{d}" fill="{c}"/>' for d, c in pieces)
    d_all = "".join(d for d, _ in pieces)
    return (f'<g filter="url(#glass)">{fills}</g>'
            f'<path d="{d_all}" fill="none" stroke="{LEAD}" stroke-width="2.5" stroke-linejoin="round"/>'
            f'<path d="{d_all}" fill="none" stroke="#c9a66b" stroke-width=".6" stroke-linejoin="round" opacity=".45"/>')


def framed(x, y, w, h):
    """黒い金属枠と真鍮の細線。(下地, 上にかける線) を返す。"""
    return (f'<rect x="{f1(x-5)}" y="{f1(y-5)}" width="{f1(w+10)}" height="{f1(h+10)}" rx="3" fill="#15100c"/>',
            f'<rect x="{f1(x-4.3)}" y="{f1(y-4.3)}" width="{f1(w+8.6)}" height="{f1(h+8.6)}" rx="2.5" fill="none" stroke="url(#brass)" stroke-width="1.2"/>')


def text(th, x, y, s, size=10, anchor="middle", main=False, spacing=0):
    sp = f' letter-spacing="{spacing}"' if spacing else ""
    return (f'<text x="{f1(x)}" y="{f1(y)}" text-anchor="{anchor}" font-family="{SERIF}" font-size="{size}"{sp} '
            f'fill="{th.ink if main else th.sub}">{s}</text>')


# ───────────────────────── 開き窓(日ごと) ─────────────────────────

def week_levels(days, today, n=52):
    start = today - dt.timedelta(days=today.isoweekday() % 7 + (n - 1) * 7)  # 日曜はじまり
    vals = [[days.get((start + dt.timedelta(days=w * 7 + d)).isoformat(), 0) for d in range(7)] for w in range(n)]
    flat = quartile_levels([v for wk in vals for v in wk])
    return [flat[i * 7:(i + 1) * 7] for i in range(n)]


def window(th, weeks, ox, oy, s):
    w, h, cols, rows, gap, m = 23, 25, 7, 13, 10, 8
    sw, sh = cols * w, rows * h
    tw, tht = 4 * sw + 3 * gap + 2 * m, sh + 2 * m
    clip, base, lit, lines = "", "", "", ""
    frame = (f'<rect width="{tw}" height="{tht}" rx="4" fill="#15100c"/>'
             f'<rect x=".7" y=".7" width="{tw-1.4}" height="{tht-1.4}" rx="3.5" fill="none" stroke="url(#brass)" stroke-width="1.4"/>')
    dia = lambda cx, cy: f'M{f1(cx)} {f1(cy-h/2)}L{f1(cx+w/2)} {f1(cy)}L{f1(cx)} {f1(cy+h/2)}L{f1(cx-w/2)} {f1(cy)}Z'
    for q in range(4):
        sx, sy = m + q * (sw + gap), m
        clip += f'<clipPath id="s{q}"><rect x="{sx}" y="{sy}" width="{sw}" height="{sh}"/></clipPath>'
        frame += f'<rect x="{sx-1.5}" y="{sy-1.5}" width="{sw+3}" height="{sh+3}" fill="none" stroke="url(#brass)" stroke-width=".8" opacity=".7"/>'
        base += f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" fill="{th.gap}"/>'
        for r in range(rows):
            for c in range(cols):
                lvl = weeks[q * rows + r][c]
                hue = GREEN if c in (0, 6) else (HONEY if (r + c) % 2 else AMBER)
                d = dia(sx + c * w + w / 2, sy + r * h + h / 2)
                base += f'<path d="{d}" fill="{th.glass(hue, lvl)}"/>'
                if lvl:
                    lit += f'<path d="{d}" fill="{hue}" opacity="{LIT[lvl]}"/>'
        seg = ""
        for k in range(-rows - 2, cols + rows + 2):
            xa = sx + w / 2 + k * w
            seg += f'M{f1(xa)} {sy}l{f1(sh*w/h)} {sh}M{f1(xa)} {sy}l{f1(-sh*w/h)} {sh}'
        lines += (f'<g clip-path="url(#s{q})"><path d="{seg}" fill="none" stroke="{LEAD}" stroke-width="2.8"/>'
                  f'<path d="{seg}" fill="none" stroke="#c9a66b" stroke-width=".7" opacity=".45"/></g>')
    glow = (f'<g filter="url(#halo)" opacity=".38">{lit}</g>', f'<g filter="url(#bloom)" opacity=".6">{lit}</g>') if th.dark else ("", "")
    body = f'<g transform="translate({ox} {oy}) scale({s})">{glow[0]}{frame}<g filter="url(#glass)">{base}</g>{lines}{glow[1]}</g>'
    return clip, body, tw * s, tht * s


# ───────────────────────── 回るランプ(言語の割合) ─────────────────────────

def lamp(th, cx, y0, on, hue_of, n=12, frames=36, dur=90):
    """12角の笠。面ごとの形を回転角ごとに前計算し、SVGのアニメーションで変形させる。"""
    tiers = [(8, 0), (27, 9), (43, 25), (53, 45), (55, 60)]
    tilt = -0.14  # 見上げる角度。手前の縁が少し上がり、笠の内側がのぞく

    def pt(a, r, y):
        t = math.radians(a)
        return f"{f1(cx + r * math.sin(t))} {f1(y0 + y + r * math.cos(t) * tilt)}"

    wrap = lambda a: (a + 180) % 360 - 180
    step, gapdeg, panels = 360 / n, 1.6, ""
    for j in range(len(tiers) - 1):
        (ra, ya), (rb, yb) = tiers[j], tiers[j + 1]
        for i in range(n):
            vals = []
            for k in range(frames + 1):
                rot = 360 * k / frames
                a, b, c = wrap(i * step + gapdeg + rot), wrap((i + 1) * step - gapdeg + rot), wrap((i + .5) * step + rot)
                if abs(c) >= 90 + step / 2:
                    a = b = math.copysign(90, c)  # 裏側の面は縁に畳む
                else:
                    a, b = max(-90, min(90, a)), max(-90, min(90, b))
                    if a > b:
                        a = b = math.copysign(90, c)
                vals.append(f"M{pt(a, ra, ya)}L{pt(b, ra, ya)}L{pt(b, rb, yb)}L{pt(a, rb, yb)}Z")
            hue = hue_of(j, i)
            col = hue if on else th.glass(hue, 0)
            panels += (f'<path fill="{col}" d="{vals[0]}"><animate attributeName="d" dur="{dur}s" '
                       f'repeatCount="indefinite" values="{";".join(vals)}"/></path>')
    sil = "M" + "L".join(f"{cx - r - 1} {y0 + y}" for r, y in tiers) + "L" + "L".join(f"{cx + r + 1} {y0 + y}" for r, y in reversed(tiers)) + "Z"
    rb, yb = tiers[-1]
    ry = rb * abs(tilt)
    glow = f'<circle cx="{cx}" cy="{y0+50}" r="100" fill="url(#lg)"/>' if (on and th.dark) else ""
    inside = (f'<ellipse cx="{cx}" cy="{y0+yb}" rx="{rb-1.5}" ry="{f1(ry-1)}" fill="#ffd992"/>'
              f'<ellipse cx="{cx}" cy="{y0+yb+1}" rx="22" ry="4.5" fill="#fff6dc" filter="url(#soft)"/>') if on else \
        f'<ellipse cx="{cx}" cy="{y0+yb}" rx="{rb-1.5}" ry="{f1(ry-1)}" fill="#1a130e"/>'
    return (f'{glow}<line x1="{cx}" y1="0" x2="{cx}" y2="{y0-8}" stroke="#8a6a34" stroke-width="2.4" stroke-dasharray="5 2"/>'
            f'<path d="M{cx-7} {y0-9}h14l3 9h-20Z" fill="url(#stem)"/>'
            f'<clipPath id="lc"><path d="{sil}"/><ellipse cx="{cx}" cy="{y0+yb}" rx="{rb+1}" ry="{f1(ry+1)}"/></clipPath>'
            f'<path d="{sil}" fill="{LEAD}"/><ellipse cx="{cx}" cy="{y0+yb}" rx="{rb+1}" ry="{f1(ry+1)}" fill="{LEAD}"/>'
            f'{panels}<g clip-path="url(#lc)"><rect x="{cx-60}" y="{y0-4}" width="120" height="84" fill="url(#shade)" opacity="{1 if th.dark else .55}"/></g>'
            f'{inside}<ellipse cx="{cx}" cy="{y0+yb}" rx="{rb}" ry="{f1(ry)}" fill="none" stroke="url(#brass)" stroke-width="1.6"/>')


def language_split(languages):
    """上位3言語 + その他 を、(色, 名前, 割合, 笠の枚数) にする。"""
    items = list(languages.items())
    tot = sum(v for _, v in items) or 1
    names = [n for n, _ in items[:3]] + (["その他"] if len(items) > 3 else [])
    shares = [v / tot for _, v in items[:3]] + ([sum(v for _, v in items[3:]) / tot] if len(items) > 3 else [])
    cols = [max(1, round(s * 12)) for s in shares]
    cols[0] += 12 - sum(cols)
    return list(zip((AMBER, BORDEAUX, HONEY, GREEN), names, shares, cols))


def legend(th, split, x, y):
    out = ""
    for i, (hue, name, share, _) in enumerate(split):
        yy, bar = y + i * 21, max(4, share * 120)
        out += (leaded([(f"M{x} {yy-5}l6 6l-6 6l-6 -6Z", th.glass(hue, 4))])
                + text(th, x + 16, yy + 5, name, 12.5, "start", main=True, spacing=.5)
                + leaded([(f"M{x+88} {yy-2.5}h{f1(bar)}v7h{f1(-bar)}Z", th.glass(hue, 3))]))
    return out


# ───────────────────────── 吊りガラス(曜日) ─────────────────────────

def pendants(th, wdays, x0, dx):
    lv, out = spread_levels(wdays), ""
    for k in range(7):
        x, y = x0 + k * dx, 62 + (14 if k % 2 else 0)
        hue = GREEN if k >= 5 else (HONEY if k % 2 else AMBER)
        body = f"M{x} {y+5}C{x+13} {y+12} {x+12} {y+31} {x} {y+33}C{x-12} {y+31} {x-13} {y+12} {x} {y+5}Z"
        glow = (f'<circle cx="{x}" cy="{y+20}" r="20" fill="{hue}" filter="url(#halo)" opacity="{0.09 * lv[k]:.2f}"/>'
                if th.dark and lv[k] else "")
        out += (f'<g class="sw" style="transform-origin:{x}px 8px;animation-delay:-{k * 1.3:.1f}s">{glow}'
                f'<line x1="{x}" y1="8" x2="{x}" y2="{y}" stroke="#8a6a34" stroke-width="1.1"/>'
                f'{leaded([(body, th.glass(hue, lv[k]))])}'
                f'<path d="M{x} {y+6}V{y+32}M{x-10.5} {y+19}H{x+10.5}" stroke="{LEAD}" stroke-width="1.5"/>'
                f'<path d="M{x-4} {y+6}h8l-1.5 -7h-5Z" fill="url(#stem)"/></g>'
                + text(th, x, 134, "月火水木金土日"[k], 10.5))
    return out


# ───────────────────────── 欄間(時間帯) ─────────────────────────

def transom(th, hours, x, y, w, h):
    lv, pw = spread_levels(hours), w / 24
    pieces, lit = [], ""
    for i in range(24):
        d = f"M{f1(x+i*pw)} {y}h{f1(pw)}v{h}h{f1(-pw)}Z"
        hue = HONEY if i % 2 else AMBER
        pieces.append((d, th.glass(hue, lv[i])))
        if lv[i]:
            lit += f'<path d="{d}" fill="{hue}" opacity="{LIT[lv[i]]}"/>'
    glow = f'<g filter="url(#bloom)" opacity=".45">{lit}</g>' if th.dark else ""
    ticks = "".join(text(th, x + hr * pw, y - 9, hr) for hr in (0, 6, 12, 18, 24))
    under, over = framed(x, y, w, h)
    return f"{ticks}{under}{leaded(pieces)}{glow}{over}"


# ───────────────────────── 脇窓(月ごと) ─────────────────────────

def month_totals(days, today, n=36):
    out, y, m = [], today.year, today.month
    for _ in range(n):
        key = f"{y:04d}-{m:02d}"
        out.append(sum(v for d, v in days.items() if d.startswith(key)))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def sidelight(th, levels, x, y, w, h, uid):
    n, rh, dip = len(levels), h / len(levels), 7
    pieces, lit = [], ""
    for i, lvl in enumerate(levels):
        ya, yb = y + i * rh - dip, y + (i + 1) * rh - dip
        d = f"M{x} {f1(ya)}L{x+w/2} {f1(ya+2*dip)}L{x+w} {f1(ya)}V{f1(yb)}L{x+w/2} {f1(yb+2*dip)}L{x} {f1(yb)}Z"
        hue = MOSS if i % 2 else GREEN
        pieces.append((d, th.glass(hue, lvl)))
        if lvl:
            lit += f'<path d="{d}" fill="{hue}" opacity="{LIT[lvl]}"/>'
    glow = (f'<g filter="url(#halo)" opacity=".4">{lit}</g>', f'<g filter="url(#bloom)" opacity=".55">{lit}</g>') if th.dark else ("", "")
    under, over = framed(x, y, w, h)
    return (f'<clipPath id="{uid}"><rect x="{x}" y="{f1(y)}" width="{w}" height="{f1(h)}"/></clipPath>'
            f'<g clip-path="url(#{uid})">{glow[0]}</g>{under}<rect x="{x}" y="{f1(y)}" width="{w}" height="{f1(h)}" fill="{th.gap}"/>'
            f'<g clip-path="url(#{uid})">{leaded(pieces)}{glow[1]}</g>{over}')


# ───────────────────────── 下段のグラフ ─────────────────────────

def grid_chart(th, x, y, fracs, rows, pw, ph, hue):
    """ガラスの格子のグラフ。列ごとに、下から灯った枚数が量(0〜1)を表す。"""
    pieces, lit = [], ""
    for c, fr in enumerate(fracs):
        full = int(fr * rows + 1e-9)
        rem = fr * rows - full
        for r in range(rows):
            if r < full:
                lvl = 3
            elif r == full and (rem > .12 or (fr > 0 and full == 0)):
                lvl = 2 if rem >= .5 else 1
            else:
                lvl = 0
            d = f"M{f1(x + c * pw)} {f1(y + (rows - 1 - r) * ph)}h{f1(pw)}v{f1(ph)}h{f1(-pw)}Z"
            pieces.append((d, th.glass(hue, lvl)))
            if lvl:
                lit += f'<path d="{d}" fill="{hue}" opacity="{LIT[lvl]}"/>'
    glow = f'<g filter="url(#bloom)" opacity=".4">{lit}</g>' if th.dark else ""
    under, over = framed(x, y, len(fracs) * pw, rows * ph)
    return f"{under}{leaded(pieces)}{glow}{over}"


def charts(th, st, months):
    days, out, y = st["days"], "", 500
    caption = lambda cx, cy, s: text(th, cx, cy, s, 10.5, spacing=3)
    # 累計の伸び
    cum, run = [], st["total"] - sum(months)
    for v in months:
        run += v
        cum.append(run / st["total"])
    ax, pw = 61, 342 / len(months)
    first = min(days)[:7].replace("-", ".")
    out += (grid_chart(th, ax, y, cum, 10, pw, 9, AMBER) + text(th, ax, y + 106, first, anchor="start")
            + text(th, ax + 342, y + 106, "いま", anchor="end") + caption(ax + 171, y + 126, "累計コミット"))
    # 一日の本数ごとの日数
    edges = [1, 2, 4, 8, 16, 32]
    hist = [sum(1 for v in days.values() if lo <= v < hi) for lo, hi in zip(edges, edges[1:] + [10 ** 9])]
    bx, pw = 453, 26
    out += grid_chart(th, bx, y, [v / max(hist) for v in hist], 10, pw, 9, HONEY)
    out += "".join(text(th, bx + (i + .5) * pw, y + 106, f"{e}{'〜' if i == 5 else ''}") for i, e in enumerate(edges))
    out += caption(bx + 3 * pw, y + 126, "一日の本数")
    # 年ごと(直近4年まで)
    years = sorted({d[:4] for d in days})[-4:]
    per = [sum(v for d, v in days.items() if d.startswith(yr)) for yr in years]
    cx, pw = 659, 120 / len(years)
    out += grid_chart(th, cx, y, [v / max(per) for v in per], 10, pw, 9, AMBER)
    out += "".join(text(th, cx + (i + .5) * pw, y + 106, "'" + yr[2:]) for i, yr in enumerate(years))
    out += caption(cx + 60, y + 126, "年ごと")
    # リポジトリごと(多い順。差が大きいので平方根で縮める。多すぎる場合は上位60個)
    rc = st["repo_commits"][:60]
    top = math.sqrt(max(rc))
    out += grid_chart(th, 40, 650, [math.sqrt(v) / top for v in rc], 5, 760 / len(rc), 7, GREEN)
    out += caption(420, 706, "リポジトリごと（多い順）")
    return out


# ───────────────────────── 組み立て ─────────────────────────

def render(st, th, today):
    days = st["days"]
    last = dt.date.fromisoformat(max(days))
    months = month_totals(days, today)
    mlv = quartile_levels(months)
    split = language_split(st["languages"])
    lang_hue = [hue for hue, _, _, c in split for _ in range(c)]
    hue_of = lambda j, i: lang_hue[i] if j % 2 == 0 else mix(lang_hue[i], "#1a0f08", .25)
    ox, oy, s = 144, 200, 0.8
    clip, win, ww, wh = window(th, week_levels(days, today), ox, oy, s)
    body = (f'<style>{STYLE}</style><rect x="36" y="5" width="768" height="2.6" fill="url(#tube)"/>'
            + lamp(th, 104, 62, (today - last).days <= 14, hue_of)
            + legend(th, split, 196, 60)
            + pendants(th, st["weekdays"], 456, 52)
            + transom(th, st["hours"], ox + 4, 170, ww - 8, 16)
            + sidelight(th, mlv[:18], 52, oy + 8, 58, wh - 16, "sl")
            + sidelight(th, mlv[18:], 730, oy + 8, 58, wh - 16, "sr")
            + win
            + f'<rect x="36" y="{f1(oy + wh + 6)}" width="768" height="2.6" fill="url(#tube)"/>'
            + charts(th, st, months))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
            f'aria-label="コミットの記録を描いたステンドグラス"><defs>{DEFS}{clip}</defs>{body}</svg>\n')


README = """<div align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/glass-dark.svg">
<img src="assets/glass-light.svg" width="100%" alt="コミットの記録を描いたステンドグラス">
</picture>
</div>

<p align="center"><sub>
ランプ＝言語の割合　吊りガラス＝曜日　欄間＝時間帯　窓＝日ごとのコミット（この一年）　脇窓＝月ごと（三年）<br>
非公開リポジトリを含む集計です。毎日描き直しています。
</sub></p>
"""

PREVIEW = """<!doctype html><html lang="ja"><meta charset="utf-8"><title>プロフィール見本</title>
<style>body{margin:0;font:12px/1.6 "Segoe UI","Noto Sans JP",sans-serif}
section{padding:24px 16px}section>div{max-width:838px;margin:0 auto}img{width:100%;display:block}
p{text-align:center;font-size:12px;margin:8px 0 0}.d{background:#0d1117;color:#8b949e}.l{background:#fff;color:#59636e}</style>
<section class="d"><div><img src="assets/glass-dark.svg"><p>__LEGEND__</p></div></section>
<section class="l"><div><img src="assets/glass-light.svg"><p>__LEGEND__</p></div></section></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", help="集計値のJSONを読む(API を呼ばない)")
    ap.add_argument("--dump-stats", help="集計値をJSONに保存する")
    ap.add_argument("--preview", action="store_true", help="preview.html も書く")
    a = ap.parse_args()
    if a.stats:
        st = json.loads(Path(a.stats).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("STATS_TOKEN")
        if not token:
            sys.exit("STATS_TOKEN が設定されていません。README の「更新のしくみ」を見てください。")
        st = collect(token)
    if a.dump_stats:
        Path(a.dump_stats).write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    today = dt.datetime.now(JST).date()
    (ROOT / "assets").mkdir(exist_ok=True)
    for name in ("dark", "light"):
        (ROOT / "assets" / f"glass-{name}.svg").write_text(render(st, Theme(name), today), encoding="utf-8", newline="\n")
    (ROOT / "README.md").write_text(README, encoding="utf-8", newline="\n")
    if a.preview:
        legend_html = README.split("<sub>")[1].split("</sub>")[0].strip()
        (ROOT / "preview.html").write_text(PREVIEW.replace("__LEGEND__", legend_html), encoding="utf-8", newline="\n")
    print(f"commits={st['total']} days={len(st['days'])} repos={len(st['repo_commits'])} last={max(st['days'])}")


if __name__ == "__main__":
    main()
