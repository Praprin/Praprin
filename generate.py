#!/usr/bin/env python3
"""Draws the SVG cards for the GitHub profile README.

Runs locally or in GitHub Actions. Standard library only.
  PROFILE_TOKEN set   -> real contribution data from the GitHub GraphQL API
  PROFILE_TOKEN unset -> demo data (for previewing the layout)
"""
import base64
import datetime as dt
import json
import os
import random
import urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "cards"
CFG = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
T = dict(CFG["theme"])
# Accept colours written without "#" (e.g. "DE0C78"); stop early on anything that isn't a hex colour.
for _k, _v in list(T.items()):
    if _k == "comment" or not isinstance(_v, str) or _v == "auto":
        continue
    _h = _v.strip().lstrip("#")
    if len(_h) not in (3, 6) or any(ch not in "0123456789abcdefABCDEF" for ch in _h):
        raise SystemExit(f'theme.{_k}: "{_v}" is not a hex colour like "#DE0C78"')
    if len(_h) == 3:
        _h = "".join(ch * 2 for ch in _h)
    T[_k] = "#" + _h.upper()


def _rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _mix(a, b, t):
    a, b = _rgb(a), _rgb(b)
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def _lum(h):
    c = [v / 255 for v in _rgb(h)]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


# Derived colours: set "auto" (or delete the key) in profile.json to compute from "accent".
if T.get("heat", "auto") == "auto":
    T["heat"] = [T["card2"]] + [_mix(T["card2"], T["accent"], t) for t in (0.3, 0.5, 0.75, 1.0)]
if T.get("accent_ink", "auto") == "auto":
    T["accent_ink"] = T["bg"] if _lum(T["accent"]) > 0.35 else "#FFFFFF"

FONTS = {
    "head": ("Space Grotesk", 700, "space-grotesk-latin-700-normal.woff2"),
    "body": ("Inter", 400, "inter-latin-400-normal.woff2"),
    "bold": ("Inter", 600, "inter-latin-600-normal.woff2"),
    "mono": ("JetBrains Mono", 500, "jetbrains-mono-latin-500-normal.woff2"),
}


def e(s):
    return escape(str(s), quote=True)


def mono_w(text, size):
    return len(text) * size * 0.6


# ---------------------------------------------------------------- svg shell

def font_css(keys):
    css = []
    for k in keys:
        fam, wt, fn = FONTS[k]
        b64 = base64.b64encode((ROOT / "assets/fonts" / fn).read_bytes()).decode()
        css.append(
            f"@font-face{{font-family:'{fam}';font-weight:{wt};"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2');}}"
        )
    return "".join(css)


def svg(w, h, body, fonts=("head", "body", "mono"), extra_css="", frame=True):
    css = font_css(fonts) + f"""
.h{{font-family:'Space Grotesk',sans-serif;font-weight:700;fill:{T['text']}}}
.b{{font-family:'Inter',sans-serif;font-weight:400;fill:{T['muted']}}}
.bb{{font-family:'Inter',sans-serif;font-weight:600;fill:{T['text']}}}
.m{{font-family:'JetBrains Mono',monospace;font-weight:500;fill:{T['muted']}}}
@keyframes pulse{{0%,100%{{opacity:1}}50%{{opacity:.35}}}}
@keyframes blink{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
.pulse{{animation:pulse 1.8s ease-in-out infinite}}
.blink{{animation:blink 1.1s step-end infinite}}
""" + extra_css
    bg = ""
    if frame:
        bg = (f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="18" '
              f'fill="{T["card"]}" stroke="{T["border"]}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}"><style>{css}</style>{bg}{body}</svg>')


def chip(x, y, text, size=12, fg=None, bg=None, border=None, pad=10, h=26):
    w = mono_w(text, size) + pad * 2
    fg = fg or T["text"]
    bg = bg or T["card2"]
    border = border or T["border"]
    return (f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="{h/2}" fill="{bg}" '
            f'stroke="{border}"/><text x="{x+pad}" y="{y+h/2+size*0.36:.1f}" class="m" '
            f'font-size="{size}" style="fill:{fg}">{e(text)}</text>'), w


def write(name, content):
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    print(f"  {name:28s} {len(content)//1024:4d} KB")


# ---------------------------------------------------------------- data

QUERY = """
query($from: DateTime!, $to: DateTime!, $wfrom: DateTime!) {
  viewer {
    login
    createdAt
    year: contributionsCollection(from: $from, to: $to) {
      contributionCalendar { totalContributions
        weeks { contributionDays { date contributionCount } } }
    }
    week: contributionsCollection(from: $wfrom, to: $to) {
      commitContributionsByRepository(maxRepositories: 50) {
        repository { nameWithOwner }
        contributions { totalCount }
      }
    }
  }
}"""


def fetch(token):
    now = dt.datetime.now(dt.timezone.utc)
    variables = {
        "from": (now - dt.timedelta(days=371)).isoformat(),
        "to": now.isoformat(),
        "wfrom": (now - dt.timedelta(days=7)).isoformat(),
    }
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if "errors" in res:
        raise SystemExit(f"GraphQL error: {res['errors']}")
    v = res["data"]["viewer"]
    days = {}
    for wk in v["year"]["contributionCalendar"]["weeks"]:
        for d in wk["contributionDays"]:
            days[dt.date.fromisoformat(d["date"])] = d["contributionCount"]
    week = {r["repository"]["nameWithOwner"]: r["contributions"]["totalCount"]
            for r in v["week"]["commitContributionsByRepository"]}
    since = dt.datetime.fromisoformat(v["createdAt"].replace("Z", "+00:00")).date()
    return days, week, since, False


def demo():
    rnd = random.Random(7)
    today = dt.date.today()
    days = {}
    for i in range(371):
        d = today - dt.timedelta(days=i)
        ramp = max(0.05, 1 - i / 300)
        days[d] = 0 if rnd.random() < 0.25 else int(rnd.expovariate(1 / (40 * ramp)))
    week = {"Praprin/swipeswap": 64, "Praprin/sportiq-backend": 18,
            "Praprin/personal-os": 9, "Praprin/secret-thing": 4}
    return days, week, dt.date(2024, 3, 1), True


def stats(days):
    today = dt.date.today()
    last_year = {d: c for d, c in days.items() if (today - d).days < 365}
    total = sum(last_year.values())
    rec_day = max(last_year, key=last_year.get)
    months = {}
    for d, c in last_year.items():
        months[(d.year, d.month)] = months.get((d.year, d.month), 0) + c
    best = max(months, key=months.get)
    active = sum(1 for c in last_year.values() if c > 0)
    return dict(total=total, rec_day=rec_day, rec_val=last_year[rec_day],
                best=best, best_val=months[best], active=active)


def week_by_product(week):
    names = CFG["build_log"]["repos"]
    out = {}
    for repo, n in week.items():
        label = names.get(repo, "other private work")
        out[label] = out.get(label, 0) + n
    return sorted(out.items(), key=lambda kv: (kv[0] == "other private work", -kv[1]))


# ---------------------------------------------------------------- cards

W = 880


def card_hero():
    x0 = 44
    body = [
        f'<text x="{x0}" y="62" class="m" font-size="13" style="fill:{T["faint"]}">'
        f'{e(CFG["handle"].lower())} / README.md</text>',
        f'<text x="{x0}" y="118" class="h" font-size="44">{e(CFG["headline"])}</text>',
        f'<text x="{x0}" y="156" class="b" font-size="20">{e(CFG["subline"])}</text>',
    ]
    x = x0
    for i, t in enumerate(CFG["tags"]):
        hi = i == 0
        c, w = chip(x, 182, t, size=12,
                    fg=T["accent_ink"] if hi else T["text"],
                    bg=T["accent"] if hi else T["card2"],
                    border=T["accent"] if hi else T["border"])
        body.append(c)
        x += w + 8
    # availability badge, top right
    label = "OPEN FOR PROJECTS"
    bw = mono_w(label, 11) + 40
    bx = W - 44 - bw
    body.append(
        f'<rect x="{bx}" y="42" width="{bw}" height="28" rx="14" fill="{T["card2"]}" stroke="{T["border"]}"/>'
        f'<circle class="pulse" cx="{bx+16}" cy="56" r="4.5" fill="{T["live"]}"/>'
        f'<text x="{bx+28}" y="60" class="m" font-size="11" style="fill:{T["text"]}">{label}</text>')
    body.append(f'<text x="{W-44}" y="214" text-anchor="end" class="m" font-size="12" '
                f'style="fill:{T["faint"]}">{e(CFG["location"])}</text>')
    write("hero.svg", svg(W, 240, "".join(body)))


def card_button(c):
    text = f'{c["label"]}  {c["value"]}'
    w = int(mono_w(text, 14) + 48)
    prim = c.get("primary")
    bg = T["accent"] if prim else T["card"]
    fg = T["accent_ink"] if prim else T["text"]
    body = (f'<rect x="0.5" y="0.5" width="{w-1}" height="47" rx="14" fill="{bg}" '
            f'stroke="{T["accent"] if prim else T["border"]}"/>'
            f'<text x="24" y="29" class="m" font-size="14" style="fill:{fg}">'
            f'<tspan style="font-weight:700">{e(c["label"])}</tspan>'
            f'<tspan style="fill:{fg};opacity:.7">  {e(c["value"])}</tspan></text>')
    write(f'btn-{c["id"]}.svg', svg(w, 48, body, fonts=("mono",), frame=False))


def card_stats(s, is_demo, updated):
    tiles = [
        (f'{s["total"]:,}', "contributions", "in the last year", True),
        (f'{s["best_val"]:,}', "best month",
         dt.date(*s["best"], 1).strftime("%B %Y"), False),
        (f'{s["rec_val"]:,}', "record day", s["rec_day"].strftime("%-d %b %Y"), False),
        (f'{s["active"]}', "active days", "out of 365", False),
    ]
    body = [f'<text x="36" y="54" class="h" font-size="24">On GitHub</text>']
    note = "demo data" if is_demo else f"redrawn every night · {updated}"
    body.append(f'<text x="{W-36}" y="52" text-anchor="end" class="m" font-size="12" '
                f'style="fill:{T["faint"]}">{e(note)}</text>')
    gap, tw, ty = 14, (W - 72 - 14 * 3) / 4, 78
    for i, (big, lab, sub, hi) in enumerate(tiles):
        x = 36 + i * (tw + gap)
        fill = T["accent"] if hi else T["card2"]
        ink = T["accent_ink"] if hi else T["text"]
        sub_ink = T["accent_ink"] if hi else T["muted"]
        body.append(
            f'<rect x="{x:.1f}" y="{ty}" width="{tw:.1f}" height="118" rx="14" fill="{fill}" '
            f'stroke="{T["accent"] if hi else T["border"]}"/>'
            f'<text x="{x+20:.1f}" y="{ty+56}" class="h" font-size="40" style="fill:{ink}">{e(big)}</text>'
            f'<text x="{x+20:.1f}" y="{ty+82}" class="m" font-size="12" style="fill:{sub_ink}">{e(lab)}</text>'
            f'<text x="{x+20:.1f}" y="{ty+100}" class="m" font-size="12" '
            f'style="fill:{sub_ink};opacity:.75">{e(sub)}</text>')
    write("stats.svg", svg(W, 222, "".join(body)))


def card_heatmap(days):
    today = dt.date.today()
    weeks = 26
    start = today - dt.timedelta(days=today.weekday() + 7 * (weeks - 1))  # Monday
    cell, gap = 26, 4
    x0, y0 = 36, 104
    total = sum(c for d, c in days.items() if start <= d <= today)
    vals = sorted(c for d, c in days.items() if start <= d <= today and c > 0)

    def q(p):
        return vals[min(len(vals) - 1, int(len(vals) * p))] if vals else 1
    cuts = [q(.25), q(.5), q(.75)]

    def level(c):
        if c == 0:
            return 0
        return 1 + sum(c > k for k in cuts)

    body = [f'<text x="36" y="56" class="h" font-size="24">'
            f'<tspan style="fill:{T["accent"]}">{total:,}</tspan> contributions in the last 6 months</text>']
    last_month = None
    for w in range(weeks):
        wk_start = start + dt.timedelta(days=7 * w)
        x = x0 + w * (cell + gap)
        if wk_start.month != last_month and wk_start.day <= 7:
            body.append(f'<text x="{x}" y="{y0-12}" class="m" font-size="11">'
                        f'{wk_start.strftime("%b")}</text>')
            last_month = wk_start.month
        for d in range(7):
            day = wk_start + dt.timedelta(days=d)
            if day > today:
                continue
            c = days.get(day, 0)
            lv = level(c)
            y = y0 + d * (cell + gap)
            body.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="6" '
                        f'fill="{T["heat"][lv]}"><title>{day} · {c}</title></rect>')
            if c:
                ink = T["accent_ink"] if lv >= 3 else T["text"]
                fs = 9 if c >= 100 else 10
                body.append(f'<text x="{x+cell/2}" y="{y+cell/2+3.5}" text-anchor="middle" '
                            f'class="m" font-size="{fs}" style="fill:{ink}">{c}</text>')
    yb = y0 + 7 * (cell + gap) + 26
    body.append(f'<text x="36" y="{yb}" class="m" font-size="11" style="fill:{T["faint"]}">'
                f'contributions per day</text>')
    lx = W - 36 - 5 * 18 - 40
    body.append(f'<text x="{lx-8}" y="{yb}" text-anchor="end" class="m" font-size="11" '
                f'style="fill:{T["faint"]}">less</text>')
    for i, col in enumerate(T["heat"]):
        body.append(f'<rect x="{lx+i*18}" y="{yb-11}" width="13" height="13" rx="3" fill="{col}"/>')
    body.append(f'<text x="{lx+5*18+4}" y="{yb}" class="m" font-size="11" '
                f'style="fill:{T["faint"]}">more</text>')
    write("heatmap.svg", svg(W, yb + 30, "".join(body)))


def card_months(days):
    today = dt.date.today()
    keys = []
    y, m = today.year, today.month
    for _ in range(12):
        keys.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    totals = [sum(c for d, c in days.items() if (d.year, d.month) == k) for k in keys]
    mx = max(totals) or 1
    best = totals.index(mx)
    first = next((t for t in totals if t), 0)
    body = [f'<text x="36" y="56" class="h" font-size="24">From {first:,} to '
            f'<tspan style="fill:{T["accent"]}">{mx:,}</tspan> a month</text>']
    base, hmax = 236, 140
    slot = (W - 72) / 12
    bw = slot - 18
    for i, (k, t) in enumerate(zip(keys, totals)):
        x = 36 + i * slot + 9
        h = max(4, t / mx * hmax)
        hi = i == best
        body.append(f'<rect x="{x:.1f}" y="{base-h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="6" '
                    f'fill="{T["accent"] if hi else T["card2"]}" '
                    f'stroke="{T["accent"] if hi else T["border"]}"/>')
        body.append(f'<text x="{x+bw/2:.1f}" y="{base-h-8:.1f}" text-anchor="middle" class="m" '
                    f'font-size="11" style="fill:{T["accent"] if hi else T["text"]}">{t:,}</text>')
        label = dt.date(k[0], k[1], 1).strftime("%b")
        body.append(f'<text x="{x+bw/2:.1f}" y="{base+22}" text-anchor="middle" class="m" '
                    f'font-size="11">{label}</text>')
    body.append(f'<line x1="36" y1="{base+0.5}" x2="{W-36}" y2="{base+0.5}" stroke="{T["border"]}"/>')
    write("months.svg", svg(W, base + 44, "".join(body)))


STATUS = {"live": ("LIVE", "live"), "building": ("BUILDING", "building"),
          "private": ("PRIVATE", "private")}


def wrap(text, n):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    return lines


def card_product(p):
    w, h = 432, 300
    label, key = STATUS[p["status"]]
    col = T[key]
    body = [
        f'<text x="28" y="44" class="m" font-size="12" style="fill:{T["faint"]}">{e(p["kind"])}</text>',
    ]
    bw = mono_w(label, 11) + 34
    body.append(
        f'<rect x="{w-28-bw}" y="26" width="{bw}" height="26" rx="13" fill="{T["card2"]}" stroke="{col}"/>'
        f'<circle {"class=\"pulse\" " if p["status"] != "private" else ""}cx="{w-28-bw+14}" cy="39" r="4" fill="{col}"/>'
        f'<text x="{w-28-bw+25}" y="43" class="m" font-size="11" style="fill:{col}">{label}</text>')
    body.append(f'<text x="28" y="88" class="h" font-size="30">{e(p["name"])}</text>')
    y = 118
    for line in wrap(p["pitch"], 46)[:2]:
        body.append(f'<text x="28" y="{y}" class="b" font-size="15">{e(line)}</text>')
        y += 21
    y += 8
    for b in p["bullets"][:3]:
        body.append(f'<text x="28" y="{y}" class="m" font-size="12" style="fill:{T["text"]}">'
                    f'<tspan style="fill:{T["accent"]}">→ </tspan>{e(b)}</text>')
        y += 20
    x = 28
    for s in p["stack"]:
        c, cw = chip(x, h - 76, s, size=11, h=24, pad=9)
        if x + cw > w - 28:
            break
        body.append(c)
        x += cw + 6
    body.append(f'<line x1="28" y1="{h-38.5}" x2="{w-28}" y2="{h-38.5}" stroke="{T["border"]}"/>')
    has_url = bool(p.get("url"))
    cta = p["cta"] + (" →" if has_url else "")
    body.append(f'<text x="28" y="{h-15}" class="m" font-size="12" '
                f'style="fill:{T["accent"] if has_url else T["faint"]}">{e(cta)}</text>')
    write(f'product-{p["id"]}.svg', svg(w, h, "".join(body)))


def card_now(week):
    rows = week_by_product(week)
    total = sum(n for _, n in rows)
    lh = 30
    h = 96 + 30 + len(CFG["now"]["lines"]) * lh + 52 + max(1, len(rows)) * 34 + 70
    body = [
        f'<rect x="0.5" y="0.5" width="{W-1}" height="44" rx="18" fill="{T["card2"]}"/>'
        f'<rect x="0.5" y="26" width="{W-1}" height="19" fill="{T["card2"]}"/>'
        f'<line x1="0" y1="44.5" x2="{W}" y2="44.5" stroke="{T["border"]}"/>',
    ]
    for i, c in enumerate(["#FF5F57", "#FEBC2E", "#28C840"]):
        body.append(f'<circle cx="{26+i*18}" cy="22" r="6" fill="{c}" opacity=".85"/>')
    body.append(f'<text x="{W/2}" y="27" text-anchor="middle" class="m" font-size="12" '
                f'style="fill:{T["faint"]}">{e(CFG["handle"].lower())}@dev: ~</text>')
    x, y = 40, 92

    def prompt(cmd, yy):
        return (f'<text x="{x}" y="{yy}" class="m" font-size="15" style="fill:{T["text"]}">'
                f'<tspan style="fill:{T["accent"]}">$ </tspan>{e(cmd)}</text>')
    body.append(prompt("cat now.txt", y))
    y += 34
    for line in CFG["now"]["lines"]:
        body.append(f'<text x="{x}" y="{y}" class="m" font-size="14" style="fill:{T["text"]}">'
                    f'<tspan style="fill:{T["faint"]}">→ </tspan>{e(line)}</text>')
        y += lh
    y += 22
    body.append(prompt("git log --since=7.days --oneline | wc -l", y))
    y += 34
    mx = max([n for _, n in rows] or [1])
    barx, barw = x + 230, W - 40 - (x + 230) - 60
    if not rows:
        body.append(f'<text x="{x}" y="{y}" class="m" font-size="14">quiet week. thinking.</text>')
        y += 34
    for name, n in rows:
        dim = name == "other private work"
        body.append(f'<text x="{x}" y="{y}" class="m" font-size="14" '
                    f'style="fill:{T["muted"] if dim else T["text"]}">{e(name)}</text>')
        bwid = max(6, n / mx * barw)
        body.append(f'<rect x="{barx}" y="{y-13}" width="{barw}" height="16" rx="8" fill="{T["card2"]}"/>'
                    f'<rect x="{barx}" y="{y-13}" width="{bwid:.1f}" height="16" rx="8" '
                    f'fill="{T["faint"] if dim else T["accent"]}"/>')
        body.append(f'<text x="{W-40}" y="{y}" text-anchor="end" class="m" font-size="14" '
                    f'style="fill:{T["text"]}">{n}</text>')
        y += 34
    body.append(f'<text x="{x}" y="{y+6}" class="m" font-size="13" style="fill:{T["faint"]}">'
                f'{total} commits this week across private repos</text>')
    y += 44
    body.append(prompt("", y))
    body.append(f'<rect class="blink" x="{x+20}" y="{y-14}" width="9" height="18" fill="{T["accent"]}"/>')
    write("now.svg", svg(W, y + 30, "".join(body)))


def card_process(since):
    pc = CFG.get("process")
    if not pc:
        print("  (no 'process' block in profile.json, skipping process.svg)")
        return
    steps = pc["steps"]
    n = len(steps)
    hold = float(pc.get("seconds_per_step", 1.4))
    total = hold * n
    since_txt = pc.get("since") or since.strftime("%b %Y")
    a = T["accent"]

    body = [f'<text x="36" y="56" class="m" font-size="13" style="fill:{a};font-weight:700">'
            f'{e(pc["label"].upper())} · SINCE {e(since_txt.upper())}</text>',
            f'<text x="36" y="104" class="h" font-size="38">{e(pc["title"])}</text>']
    y = 140
    lines = [ln for para in pc["text"].split("\n") for ln in wrap(para, 92)]
    for line in lines:
        body.append(f'<text x="36" y="{y}" class="b" font-size="16">{e(line)}</text>')
        y += 24
    y += 14
    body.append(f'<text x="36" y="{y}" class="m" font-size="12">{e(pc["lead"])}</text>')
    y += 18

    gap, th = 12, 104
    tw = (W - 72 - gap * (n - 1)) / n
    on = 100 / n  # % of the cycle each step stays lit
    css = (f"@keyframes hl{{0%{{opacity:1}}{on:.3f}%{{opacity:1}}{on + .001:.3f}%{{opacity:.35}}"
           f"{2 * on:.3f}%{{opacity:.35}}{2 * on + .001:.3f}%{{opacity:0}}100%{{opacity:0}}}}"
           f".st{{opacity:0;animation:hl {total}s step-end infinite}}"
           )
    for i, st in enumerate(steps):
        x = 36 + i * (tw + gap)
        delay = i * hold - total  # negative: every step is already in phase at t=0
        body.append(
            f'<rect x="{x:.1f}" y="{y}" width="{tw:.1f}" height="{th}" rx="12" '
            f'fill="{T["card2"]}" stroke="{T["border"]}"/>'
            f'<rect class="st" style="animation-delay:{delay:.2f}s" x="{x + .75:.1f}" y="{y + .75}" '
            f'width="{tw - 1.5:.1f}" height="{th - 1.5}" rx="11.5" fill="none" stroke="{a}" stroke-width="1.5"/>'
            f'<text x="{x + 14:.1f}" y="{y + 24}" class="m" font-size="11" style="fill:{T["faint"]}">{i + 1:02d}</text>'
            f'<text x="{x + 14:.1f}" y="{y + 48}" class="bb" font-size="15">{e(st["name"])}</text>')
        for j, line in enumerate(wrap(st["sub"], int((tw - 28) / 6.3))[:2]):
            body.append(f'<text x="{x + 14:.1f}" y="{y + 72 + j * 16}" class="m" font-size="10.5">{e(line)}</text>')
    ly = y + th + 30
    if pc.get("loop"):
        body.append(f'<text x="36" y="{ly}" class="m" font-size="12">{e(pc["loop"])}</text>')
    yb = ly + 36
    if pc.get("cta"):
        body.append(f'<text x="{W - 36}" y="{yb}" text-anchor="end" class="m" font-size="13" '
                    f'style="fill:{a};font-weight:700">{e(pc["cta"])} →</text>')
    write("process.svg", svg(W, yb + 28, "".join(body), fonts=("head", "body", "bold", "mono"), extra_css=css))


def card_stack():
    groups = CFG["stack"]
    body = [f'<text x="36" y="56" class="h" font-size="24">Stack</text>']
    y = 92
    for g, items in groups.items():
        body.append(f'<text x="36" y="{y+17}" class="m" font-size="12" '
                    f'style="fill:{T["faint"]}">{e(g.lower())}</text>')
        x = 160
        for it in items:
            c, w = chip(x, y, it, size=13, h=28, pad=12)
            body.append(c)
            x += w + 8
        y += 42
    write("stack.svg", svg(W, y + 22, "".join(body)))


# ---------------------------------------------------------------- main

def main():
    token = os.environ.get("PROFILE_TOKEN")
    days, week, since, is_demo = fetch(token) if token else demo()
    s = stats(days)
    updated = dt.date.today().strftime("%-d %b %Y")
    print("demo data" if is_demo else "live data", "->", OUT)
    card_hero()
    for c in CFG["contacts"]:
        card_button(c)
    card_stats(s, is_demo, updated)
    card_heatmap(days)
    card_months(days)
    for p in CFG["products"]:
        card_product(p)
    card_now(week)
    card_process(since)
    card_stack()


if __name__ == "__main__":
    main()
