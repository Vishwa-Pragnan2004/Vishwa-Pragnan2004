#!/usr/bin/env python3
"""Pixel-art GitHub profile generator.

Builds five SVG cards from live GitHub data and writes them to ./assets:
  header.svg    pixel desk scene (monitor scrolls latest commits, a book per language)
  about.svg     name, tagline, follower/repo/star counts, avatar
  stats.svg     commits, pull requests, stars, best streak
  projects.svg  pinned repositories
  activity.svg  contribution grid with a spaceship that lights up active days

Usage:
  GH_TOKEN=<token> GH_USER=<login> python scripts/generate.py
  python scripts/generate.py --mock      # offline preview with sample data

Standard library only. No view counters, no CGPA, nothing else on the cards.
"""
import base64
import datetime as dt
import hashlib
import html
import json
import math
import os
import random
import sys
import textwrap
import urllib.request
from collections import Counter
from pathlib import Path

USER = os.environ.get("GH_USER", "Vishwa-Pragnan2004")
TOKEN = os.environ.get("GH_TOKEN", "")
MOCK = "--mock" in sys.argv
OUT = Path(__file__).resolve().parent.parent / "assets"

# Leave empty for the automatic "<Language> developer. Working on <repo> right now."
TAGLINE = ""
PROJECT_COUNT = 4      # how many pinned repos to show (max 6)
ACTIVITY_WEEKS = 40    # how many weeks the activity grid shows

# ---------------------------------------------------------------- palette
CARD = "#0f1a24"
BORDER = "#1f3040"
GREEN = "#4ade80"
TEXT = "#e6edf3"
MUTED = "#8aa0b5"
DIM = "#6b7f94"
MONO = "'SF Mono','Cascadia Mono','Roboto Mono',Menlo,Consolas,monospace"
LEVELS = ["#17222e", "#0e4429", "#006d32", "#26a641", "#39d353"]
LEVEL_MAP = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
             "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}

# ---------------------------------------------------------------- 5x7 pixel font
_FONT_SRC = {
    "A": ".###./#...#/#...#/#####/#...#/#...#/#...#",
    "B": "####./#...#/#...#/####./#...#/#...#/####.",
    "C": ".###./#...#/#..../#..../#..../#...#/.###.",
    "D": "####./#...#/#...#/#...#/#...#/#...#/####.",
    "E": "#####/#..../#..../####./#..../#..../#####",
    "F": "#####/#..../#..../####./#..../#..../#....",
    "G": ".###./#...#/#..../#.###/#...#/#...#/.###.",
    "H": "#...#/#...#/#...#/#####/#...#/#...#/#...#",
    "I": ".###./..#../..#../..#../..#../..#../.###.",
    "J": "..###/...#./...#./...#./...#./#..#./.##..",
    "K": "#...#/#..#./#.#../##.../#.#../#..#./#...#",
    "L": "#..../#..../#..../#..../#..../#..../#####",
    "M": "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#",
    "N": "#...#/##..#/#.#.#/#..##/#...#/#...#/#...#",
    "O": ".###./#...#/#...#/#...#/#...#/#...#/.###.",
    "P": "####./#...#/#...#/####./#..../#..../#....",
    "Q": ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#",
    "R": "####./#...#/#...#/####./#.#../#..#./#...#",
    "S": ".####/#..../#..../.###./....#/....#/####.",
    "T": "#####/..#../..#../..#../..#../..#../..#..",
    "U": "#...#/#...#/#...#/#...#/#...#/#...#/.###.",
    "V": "#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
    "W": "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#",
    "X": "#...#/#...#/.#.#./..#../.#.#./#...#/#...#",
    "Y": "#...#/#...#/.#.#./..#../..#../..#../..#..",
    "Z": "#####/....#/...#./..#../.#.../#..../#####",
    "0": ".###./#...#/#..##/#.#.#/##..#/#...#/.###.",
    "1": "..#../.##../..#../..#../..#../..#../.###.",
    "2": ".###./#...#/....#/...#./..#../.#.../#####",
    "3": ".###./#...#/....#/..##./....#/#...#/.###.",
    "4": "...#./..##./.#.#./#..#./#####/...#./...#.",
    "5": "#####/#..../####./....#/....#/#...#/.###.",
    "6": ".###./#..../#..../####./#...#/#...#/.###.",
    "7": "#####/....#/...#./..#../.#.../.#.../.#...",
    "8": ".###./#...#/#...#/.###./#...#/#...#/.###.",
    "9": ".###./#...#/#...#/.####/....#/....#/.###.",
    "-": "...../...../...../#####/...../...../.....",
    "_": "...../...../...../...../...../...../#####",
    ".": "...../...../...../...../...../...../..#..",
    ":": "...../..#../...../...../...../..#../.....",
    ">": "#..../.#.../..#../...#./..#../.#.../#....",
    "/": "....#/....#/...#./..#../.#.../#..../#....",
    "?": ".###./#...#/....#/...#./..#../...../..#..",
    " ": "...../...../...../...../...../...../.....",
}
FONT = {k: v.split("/") for k, v in _FONT_SRC.items()}


def esc(s):
    return html.escape(str(s), quote=False)


def attr(s):
    return html.escape(str(s), quote=True)


def ptext_width(s, px):
    return len(s) * 6 * px - px


def ptext(x, y, s, px, fill, anchor="start"):
    """Draw text with the 5x7 pixel font as one <path>."""
    s = s.upper()
    adv = 6 * px
    if anchor == "middle":
        x -= ptext_width(s, px) / 2
    elif anchor == "end":
        x -= ptext_width(s, px)
    segs = []
    for i, ch in enumerate(s):
        rows = FONT.get(ch, FONT["?"])
        for r, row in enumerate(rows):
            c = 0
            while c < 5:
                if row[c] == "#":
                    c2 = c
                    while c2 < 5 and row[c2] == "#":
                        c2 += 1
                    segs.append("M%g %gh%gv%gh-%gz" % (
                        x + i * adv + c * px, y + r * px,
                        (c2 - c) * px, px, (c2 - c) * px))
                    c = c2
                else:
                    c += 1
    return '<path d="%s" fill="%s"/>' % ("".join(segs), fill)


# ---------------------------------------------------------------- data
QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    avatarUrl
    followers { totalCount }
    allRepos: repositories(ownerAffiliations: OWNER, privacy: PUBLIC) { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        name description stargazerCount
        primaryLanguage { name color }
      }
    }
    pinnedItems(first: 6, types: REPOSITORY) {
      nodes {
        ... on Repository {
          name description stargazerCount
          primaryLanguage { name color }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel weekday } }
      }
    }
  }
}
"""


def _request(url, body=None):
    headers = {"User-Agent": "profile-art", "Accept": "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def http_json(url, body=None):
    return json.loads(_request(url, body))


def streaks(days):
    best = run = 0
    for _, n in days:
        run = run + 1 if n > 0 else 0
        best = max(best, run)
    i = len(days) - 1
    if i >= 0 and days[i][1] == 0:  # today may simply not have a commit yet
        i -= 1
    cur = 0
    while i >= 0 and days[i][1] > 0:
        cur += 1
        i -= 1
    return best, cur


def _lang(node):
    pl = node.get("primaryLanguage") or {}
    return pl.get("name") or "", pl.get("color") or "#8b949e"


def _project(node):
    name, color = _lang(node)
    return {"name": node["name"], "desc": (node.get("description") or "").strip(),
            "stars": node.get("stargazerCount", 0), "lang": name, "color": color}


def avatar_data_uri(url):
    sep = "&" if "?" in url else "?"
    raw = _request(url + sep + "s=240")
    mime = "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/png"
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode())


def commit_lines_live():
    lines = []
    try:
        events = http_json("https://api.github.com/users/%s/events/public?per_page=50" % USER)
    except Exception as exc:  # events are decoration; never fail the run for them
        print("events unavailable:", exc, file=sys.stderr)
        return lines
    for ev in events:
        if ev.get("type") != "PushEvent":
            continue
        repo = ev["repo"]["name"].split("/")[-1]
        commits = ev.get("payload", {}).get("commits") or []
        if not commits:
            lines.append((repo + ":", "pushed updates"))
        for c in reversed(commits):
            lines.append((repo + ":", c["message"].splitlines()[0]))
        if len(lines) >= 12:
            break
    return lines[:12]


def fetch_live():
    res = http_json("https://api.github.com/graphql", {"query": QUERY, "variables": {"login": USER}})
    if not (res.get("data") or {}).get("user"):
        raise RuntimeError("GitHub GraphQL error: %s" % json.dumps(res.get("errors", res))[:400])
    u = res["data"]["user"]
    cc = u["contributionsCollection"]
    cal = cc["contributionCalendar"]
    weeks = []
    for w in cal["weeks"]:
        weeks.append([(d["date"], d["contributionCount"], LEVEL_MAP.get(d["contributionLevel"], 0),
                       d["weekday"]) for d in w["contributionDays"]])
    flat = [(d[0], d[1]) for w in weeks for d in w]
    best, cur = streaks(flat)
    repos = u["repositories"]["nodes"]
    pinned = [_project(n) for n in u["pinnedItems"]["nodes"] if n]
    recent = [_project(n) for n in repos]
    projects = (pinned or recent)[:min(PROJECT_COUNT, 6)]
    counts = Counter()
    colors = {}
    for n in repos:
        name, color = _lang(n)
        if name:
            counts[name] += 1
            colors[name] = color
    langs = [(n, colors[n], c) for n, c in counts.most_common()]
    try:
        avatar = avatar_data_uri(u["avatarUrl"])
    except Exception as exc:
        print("avatar unavailable:", exc, file=sys.stderr)
        avatar = None
    return {
        "login": u["login"], "followers": u["followers"]["totalCount"],
        "repo_count": u["allRepos"]["totalCount"],
        "stars": sum(n.get("stargazerCount", 0) for n in repos),
        "commits": cc["totalCommitContributions"], "prs": cc["totalPullRequestContributions"],
        "total": cal["totalContributions"], "weeks": weeks, "best": best, "cur": cur,
        "projects": projects, "langs": langs,
        "working_on": repos[0]["name"] if repos else "",
        "commit_lines": commit_lines_live(), "avatar": avatar,
    }


def mock():
    rnd = random.Random(3)
    weeks = []
    day = dt.date(2025, 12, 7) - dt.timedelta(days=52 * 7 + 1)
    day -= dt.timedelta(days=(day.weekday() + 1) % 7)  # back to a Sunday
    flat = []
    for _ in range(53):
        wk = []
        for _ in range(7):
            n = rnd.choice([0, 0, 0, 0, 1, 2, 3, 5, 8]) if rnd.random() < 0.55 else 0
            if day > dt.date(2025, 12, 6) - dt.timedelta(days=3):
                n = rnd.choice([1, 2, 4])
            lvl = 0 if n == 0 else 1 if n < 2 else 2 if n < 4 else 3 if n < 7 else 4
            wk.append((day.isoformat(), n, lvl, (day.weekday() + 1) % 7))
            flat.append((day.isoformat(), n))
            day += dt.timedelta(days=1)
        weeks.append(wk)
    best, cur = streaks(flat)
    proj = [
        {"name": "Pharm-AI-Nexus", "desc": "", "stars": 0, "lang": "TypeScript", "color": "#3178c6"},
        {"name": "Rag-based-customer-care-AI", "desc": "", "stars": 0, "lang": "Python", "color": "#3572A5"},
        {"name": "Insider-Threat-Behavioral-Intelligence-System", "desc": "", "stars": 0, "lang": "Python", "color": "#3572A5"},
        {"name": "Food-Freshness-Monitoring-Platform", "desc": "", "stars": 0, "lang": "Python", "color": "#3572A5"},
    ]
    langs = [("Python", "#3572A5", 14), ("TypeScript", "#3178c6", 6), ("Jupyter Notebook", "#DA5B0B", 3),
             ("HTML", "#e34c26", 2), ("JavaScript", "#f1e05a", 2), ("C++", "#f34b7d", 1), ("Shell", "#89e051", 1)]
    lines = [("Mock-Forge:", "Auto-wrap bare LaTeX commands"), ("Mock-Forge:", "Custom test builder started"),
             ("KhataFlow:", "Use DATABASE_URL_UNPOOLED"), ("KhataFlow:", "Push database schema on deploy"),
             ("KhataFlow:", "Trigger Vercel redeploy"), ("Pharm-AI-Nexus:", "Add agent routing layer"),
             ("Insider-Threat:", "Tune anomaly threshold"), ("Food-Freshness:", "Retrain CNN on new batch")]
    return {"login": USER, "followers": 2, "repo_count": 24, "stars": 0, "commits": 104, "prs": 3,
            "total": sum(n for _, n in flat), "weeks": weeks, "best": best, "cur": cur,
            "projects": proj, "langs": langs, "working_on": "Mock-forge",
            "commit_lines": lines, "avatar": None}


# ---------------------------------------------------------------- svg helpers
def svg_open(w, h, extra=""):
    return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d"%s>' % (w, h, w, h, extra)


def card_open(w, h, label):
    return (svg_open(w, h, ' role="img" aria-label="%s"' % attr(label)) +
            '<rect x="1" y="1" width="%d" height="%d" rx="10" fill="%s" stroke="%s" stroke-width="2"/>'
            % (w - 2, h - 2, CARD, BORDER))


def shade(hexcolor, amt):
    """Lighten (amt>0) or darken (amt<0) a #rrggbb colour."""
    h = hexcolor.lstrip("#")
    if len(h) != 6:
        return "#8b949e"
    rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    if amt >= 0:
        rgb = [round(c + (255 - c) * amt) for c in rgb]
    else:
        rgb = [round(c * (1 + amt)) for c in rgb]
    return "#%02x%02x%02x" % tuple(rgb)


def identicon(seed, x, y, cell):
    """8x8 mirrored pixel icon derived from a name."""
    h = hashlib.sha256(seed.encode()).digest()
    for _ in range(8):
        if sum(bin(b).count("1") for b in h[:4]) >= 12:
            break
        h = hashlib.sha256(h).digest()
    palette = ["#2f6fed", "#4aa3ff", "#7cc4ff", "#1c4ba0", "#5b8def"]
    out = []
    for r in range(8):
        for c in range(4):
            if (h[(r * 4 + c) % 32] >> ((r + c) % 8)) & 1:
                col = palette[h[(r * 4 + c + 11) % 32] % len(palette)]
                out.append('<rect x="%g" y="%g" width="%g" height="%g" fill="%s"/>' % (x + c * cell, y + r * cell, cell, cell, col))
                out.append('<rect x="%g" y="%g" width="%g" height="%g" fill="%s"/>' % (x + (7 - c) * cell, y + r * cell, cell, cell, col))
    return '<g shape-rendering="crispEdges">%s</g>' % "".join(out)


# ---------------------------------------------------------------- header scene
def header(d):
    P, W, H = 6, 160, 70
    o = [svg_open(W * P, H * P, ' role="img" aria-label="Pixel-art desk scene"')]
    o.append('<defs><clipPath id="frame"><rect width="%d" height="%d" rx="14"/></clipPath>'
             '<clipPath id="scr"><rect x="%d" y="%d" width="%d" height="%d"/></clipPath>'
             '<clipPath id="scroll"><rect x="%d" y="%d" width="%d" height="%d"/></clipPath></defs>'
             % (W * P, H * P, 62 * P, 14 * P, 46 * P, 18 * P, 62 * P, 14 * P + 16, 46 * P, 18 * P - 16))
    o.append('<g clip-path="url(#frame)" shape-rendering="crispEdges">')

    def R(x, y, w, h, c, extra=""):
        o.append('<rect x="%g" y="%g" width="%g" height="%g" fill="%s"%s/>' % (x * P, y * P, w * P, h * P, c, extra))

    # wall + floor
    R(0, 0, W, 52, "#1c2438")
    for x in range(0, W, 8):
        R(x, 0, 1, 52, "#19213a")
    R(0, 50, W, 2, "#2a3350")
    R(0, 52, W, 18, "#6b4429")
    for i, y in enumerate((52, 58, 64)):
        R(0, y, W, 1, "#55361f")
        for x in range(i * 11 % 23, W, 23):
            R(x, y + 1, 1, 5, "#55361f")

    # window with sun and cloud
    R(6, 36, 34, 2, "#3b2f2a")
    R(8, 8, 30, 28, "#33405e")
    R(10, 10, 26, 24, "#68b4ea")
    R(26, 12, 5, 5, "#ffd84a")
    R(12, 14, 8, 2, "#ffffff")
    R(14, 12, 5, 2, "#ffffff")
    R(22, 10, 2, 24, "#33405e")
    R(10, 21, 26, 2, "#33405e")

    # plant
    R(24, 30, 2, 13, "#2f8f4e")
    R(20, 32, 4, 2, "#3fb968")
    R(26, 28, 5, 2, "#3fb968")
    R(21, 36, 3, 2, "#3fb968")
    R(26, 34, 4, 2, "#3fb968")
    R(22, 29, 3, 2, "#3fb968")
    R(20, 43, 10, 2, "#c96a46")
    R(21, 45, 8, 7, "#b5573a")

    # shelves with one book per language
    langs = list(d["langs"])

    def shelf(y_plank, x0, x1, hmin, hmax):
        R(x0 - 1, y_plank, x1 - x0 + 2, 2, "#4b3425")
        R(x0 - 1, y_plank + 2, x1 - x0 + 2, 1, "#2d1f15")
        x = x0
        while langs:
            name, color, _ = langs[0]
            hb = hashlib.sha256(name.encode()).digest()
            w = 3 + hb[0] % 2
            h = hmin + hb[1] % (hmax - hmin + 1)
            if x + w > x1:
                break
            langs.pop(0)
            R(x, y_plank - h, w, h, color)
            R(x, y_plank - h, 1, h, "#ffffff", ' opacity=".2"')
            R(x + w - 1, y_plank - h, 1, h, "#000000", ' opacity=".25"')
            R(x, y_plank - h + 2, w, 1, "#ffffff", ' opacity=".35"')
            x += w + 1

    shelf(22, 114, 156, 7, 10)
    shelf(32, 114, 156, 5, 8)

    # clock
    o.append('<circle cx="%d" cy="%d" r="30" fill="#f4efe0" stroke="#2b2b2b" stroke-width="4"/>' % (142 * P, 7 * P))
    o.append('<g stroke="#2b2b2b" stroke-width="4" stroke-linecap="square">'
             '<line x1="%d" y1="%d" x2="%d" y2="%d"/><line x1="%d" y1="%d" x2="%d" y2="%d"/></g>'
             % (142 * P, 7 * P, 142 * P - 10, 7 * P - 10, 142 * P, 7 * P, 142 * P + 6, 7 * P - 18))

    # desk
    R(40, 38, 92, 2, "#8a5a34")
    R(40, 40, 92, 1, "#5e3b20")
    R(42, 41, 3, 11, "#6b4429")
    R(127, 41, 3, 11, "#6b4429")
    R(46, 41, 80, 11, "#2d1d12", ' opacity=".35"')

    # lamp
    o.append('<polygon points="%d,%d %d,%d %d,%d %d,%d" fill="#f2c14e" opacity=".07"/>'
             % (47 * P, 20 * P, 57 * P, 20 * P, 66 * P, 38 * P, 40 * P, 38 * P))
    R(51, 22, 1, 16, "#2a2f3d")
    R(47, 37, 9, 1, "#2a2f3d")
    R(47, 17, 10, 5, "#f2c14e")
    R(48, 16, 8, 1, "#f2c14e")
    R(48, 22, 8, 1, "#b88a22")

    # monitor
    R(60, 12, 50, 24, "#2b3142")
    R(62, 14, 46, 18, "#0b1713")
    R(83, 36, 4, 2, "#3a4156")
    R(78, 37, 14, 1, "#3a4156")
    R(108, 34, 1, 1, GREEN)
    lines = list(d["commit_lines"]) or [("repo:", "no recent pushes yet")]
    while len(lines) < 8:
        lines = lines + lines
    lh = 11
    o.append('<g clip-path="url(#scr)"><rect x="%d" y="%d" width="%d" height="%d" fill="#0b1713"/>'
             % (62 * P, 14 * P, 46 * P, 18 * P))
    o.append('<text x="%d" y="%d" font-family="%s" font-size="8" fill="#6ee7a0" shape-rendering="auto">$ git log --oneline'
             '<tspan fill="#6ee7a0">_<animate attributeName="opacity" values="1;0;1" dur="1s" repeatCount="indefinite"/></tspan></text>'
             % (62 * P + 6, 14 * P + 10, MONO))
    o.append('<g clip-path="url(#scroll)" shape-rendering="auto"><g>'
             '<animateTransform attributeName="transform" type="translate" from="0 0" to="0 -%d" dur="%ds" repeatCount="indefinite"/>' % (len(lines) * lh, len(lines) * 2))
    for rep in range(2):
        for i, (repo, msg) in enumerate(lines):
            text = (repo + " " + msg)
            if len(text) > 47:
                msg = msg[: max(0, 46 - len(repo) - 1)] + "…"
            y = 14 * P + 14 + 10 + (rep * len(lines) + i) * lh
            o.append('<text x="%d" y="%d" font-family="%s" font-size="8" fill="#b6f2c4"><tspan fill="#79c0ff">%s</tspan> %s</text>'
                     % (62 * P + 6, y, MONO, esc(repo), esc(msg)))
    o.append("</g></g></g>")

    # mug with steam, keyboard
    R(114, 34, 4, 4, "#f3f4f6")
    R(118, 35, 1, 2, "#f3f4f6")
    for i, dx in enumerate((115, 117)):
        o.append('<rect x="%g" y="%g" width="%g" height="%g" fill="#cbd5e1" opacity="0">'
                 '<animate attributeName="opacity" values="0;.6;0" dur="2.4s" begin="%.1fs" repeatCount="indefinite"/>'
                 '<animateTransform attributeName="transform" type="translate" values="0 0;0 -14" dur="2.4s" begin="%.1fs" repeatCount="indefinite"/></rect>'
                 % (dx * P, 32 * P, P, 2 * P, i * 1.1, i * 1.1))
    R(94, 37, 14, 1, "#4b5370")

    # chair
    R(70, 44, 20, 3, "#232838")
    R(79, 47, 2, 4, "#232838")
    R(73, 51, 14, 1, "#232838")
    R(73, 52, 2, 1, "#232838")
    R(85, 52, 2, 1, "#232838")
    R(88, 36, 3, 10, "#232838")

    # cat + zzz
    R(114, 50, 5, 1, "#e08a3c")
    R(113, 48, 1, 3, "#e08a3c")
    R(118, 48, 12, 5, "#e08a3c")
    R(129, 46, 5, 6, "#e08a3c")
    R(129, 45, 1, 1, "#e08a3c")
    R(133, 45, 1, 1, "#e08a3c")
    R(121, 48, 1, 2, "#b86a22")
    R(124, 48, 1, 2, "#b86a22")
    R(127, 48, 1, 2, "#b86a22")
    R(131, 49, 2, 1, "#2b1d12")
    for i in range(2):
        o.append('<text x="%d" y="%d" font-family="%s" font-size="%d" font-weight="700" fill="#9fb3c8" opacity="0" shape-rendering="auto">z'
                 '<animate attributeName="opacity" values="0;.9;0" dur="3s" begin="%ds" repeatCount="indefinite"/>'
                 '<animateTransform attributeName="transform" type="translate" values="0 0;8 -16" dur="3s" begin="%ds" repeatCount="indefinite"/></text>'
                 % (135 * P, 44 * P, MONO, 12 + i * 4, i, i))

    # name plate
    name = d["login"]
    R(46, 2, 68, 9, "#2b2420")
    R(47, 3, 66, 7, "#f1e7c8")
    px = min(0.8, 60.0 / (max(len(name), 1) * 6))
    o.append(ptext(80 * P - ptext_width(name, px * P) / 2, 3.5 * P + (7 - 7 * px) * P / 2 - 0.5 * P, name, px * P, "#2b2420"))

    o.append("</g>")
    o.append('<rect x="1" y="1" width="%d" height="%d" rx="14" fill="none" stroke="%s" stroke-width="2"/>' % (W * P - 2, H * P - 2, BORDER))
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- about
def about(d):
    W, H = 900, 190
    o = [card_open(W, H, "About")]
    o.append(ptext(36, 28, "> ABOUT", 2, GREEN))
    o.append('<text x="36" y="96" font-family="%s" font-size="34" font-weight="700" fill="%s">%s</text>' % (MONO, TEXT, esc(d["login"])))
    top = d["langs"][0][0] if d["langs"] else "Software"
    tagline = TAGLINE or ("%s developer. Working on %s right now." % (top, d["working_on"]) if d["working_on"] else "%s developer." % top)
    o.append('<text x="36" y="128" font-family="%s" font-size="15" fill="%s">%s</text>' % (MONO, MUTED, esc(tagline)))
    meta = "%d followers  ·  %d repositories  ·  ★ %d stars" % (d["followers"], d["repo_count"], d["stars"])
    o.append('<text x="36" y="160" font-family="%s" font-size="12" fill="%s">%s</text>' % (MONO, DIM, esc(meta)))
    o.append('<rect x="736" y="31" width="128" height="128" rx="12" fill="#0b1219" stroke="#2a3b4d" stroke-width="2"/>')
    if d["avatar"]:
        o.append('<defs><clipPath id="av"><rect x="740" y="35" width="120" height="120" rx="9"/></clipPath></defs>')
        o.append('<image x="740" y="35" width="120" height="120" href="%s" clip-path="url(#av)" '
                 'preserveAspectRatio="xMidYMid slice" style="image-rendering:pixelated"/>' % d["avatar"])
    else:
        o.append(identicon(d["login"], 748, 43, 13))
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- stats row
def stats(d):
    W, H = 900, 118
    o = [card_open(W, H, "Stats")]
    items = [("COMMITS", str(d["commits"])), ("PULL REQS", str(d["prs"])),
             ("STARS", str(d["stars"])), ("BEST STREAK", "%dD" % d["best"])]
    for i, (label, value) in enumerate(items):
        x = 36 + i * (W - 72) / 4
        o.append(ptext(x, 26, value, 5, TEXT))
        o.append('<text x="%g" y="92" font-family="%s" font-size="13" letter-spacing="1.5" fill="%s">%s</text>' % (x, MONO, MUTED, label))
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- projects
def projects(d):
    items = d["projects"]
    rows = max(1, math.ceil(len(items) / 2))
    cw, ch, gap = 418, 150, 16
    W, H = 900, 64 + rows * ch + (rows - 1) * gap + 24
    o = [card_open(W, H, "Projects")]
    o.append(ptext(36, 28, "PROJECTS", 2, GREEN))
    o.append('<line x1="%d" y1="36" x2="%d" y2="36" stroke="%s" stroke-width="2" stroke-dasharray="4 6"/>' % (36 + ptext_width("PROJECTS", 2) + 16, W - 36, BORDER))
    for i, p in enumerate(items):
        x = 24 + (i % 2) * (cw + gap)
        y = 64 + (i // 2) * (ch + gap)
        name = p["name"] if len(p["name"]) <= 28 else p["name"][:27] + "…"
        o.append('<g transform="translate(%d %d)">' % (x, y))
        o.append('<rect width="%d" height="%d" rx="8" fill="#131f2d" stroke="#24364a" stroke-width="2"/>' % (cw, ch))
        o.append('<rect x="16" y="16" width="96" height="96" rx="6" fill="#16253a"/>')
        o.append(identicon(p["name"], 24, 24, 10))
        o.append('<text x="128" y="36" font-family="%s" font-size="15" font-weight="700" fill="%s">%s</text>' % (MONO, TEXT, esc(name)))
        desc = p["desc"] or "A project in progress."
        wrapped = textwrap.wrap(desc, 34)
        if len(wrapped) > 2:
            wrapped = wrapped[:2]
            wrapped[1] = wrapped[1][:31] + "…"
        for j, line in enumerate(wrapped):
            o.append('<text x="128" y="%d" font-family="%s" font-size="12" fill="%s">%s</text>' % (62 + j * 18, MONO, MUTED, esc(line)))
        o.append('<text x="128" y="130" font-family="%s" font-size="14" font-weight="700" fill="%s">★ %d</text>' % (MONO, GREEN, p["stars"]))
        if p["lang"]:
            tw = len(p["lang"]) * 7.3
            o.append('<circle cx="%g" cy="126" r="5" fill="%s"/>' % (cw - 16 - tw - 12, p["color"]))
            o.append('<text x="%d" y="130" text-anchor="end" font-family="%s" font-size="12" fill="%s">%s</text>' % (cw - 16, MONO, MUTED, esc(p["lang"])))
        o.append("</g>")
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- activity + spaceship
SHIP = [
    "....WW......",
    "..RRWWWW....",
    "RRWWWWWWWBB.",
    "GGWWWWYYYWWB",
    "RRWWWWWWWBB.",
    "..RRWWWW....",
    "....WW......",
]
SHIP_COLORS = {"W": "#dbe7f5", "B": "#4aa3ff", "R": "#ff5d5d", "Y": "#ffd84a", "G": "#8aa0b5"}


def ship_markup():
    s = 3
    parts = []
    # engine flame (flickers) sits behind the ship
    parts.append('<g><animate attributeName="opacity" values="1;.35;1" dur=".3s" repeatCount="indefinite"/>'
                 '<rect x="-12" y="9" width="6" height="3" fill="#ffd84a"/><rect x="-6" y="9" width="6" height="3" fill="#ff9f1c"/></g>')
    for r, row in enumerate(SHIP):
        for c, ch in enumerate(row):
            if ch != ".":
                parts.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>' % (c * s, r * s, s, s, SHIP_COLORS[ch]))
    return "".join(parts)


def activity(d):
    weeks = d["weeks"][-ACTIVITY_WEEKS:]
    n = len(weeks)
    cs, pitch = 13, 16
    x0, y0 = 36, 100
    grid_w = n * pitch
    W, H = 900, 290
    DUR = 16
    o = [card_open(W, H, "Activity")]
    o.append(ptext(36, 28, "> ACTIVITY", 2, GREEN))

    # twinkling stars behind the grid
    rnd = random.Random(7)
    o.append('<g shape-rendering="crispEdges">')
    for _ in range(36):
        sx, sy = rnd.randint(30, x0 + grid_w + 10), rnd.randint(46, 262)
        o.append('<rect x="%d" y="%d" width="2" height="2" fill="#c7d7ee" opacity=".2">'
                 '<animate attributeName="opacity" values=".15;.85;.15" dur="%.1fs" begin="%.1fs" repeatCount="indefinite"/></rect>'
                 % (sx, sy, rnd.uniform(2, 5), rnd.uniform(0, 4)))
    o.append("</g>")

    # ship travels left->right between 5% and 75% of the loop; a cell lights up as the ship passes over it
    ship_w = len(SHIP[0]) * 3
    tx0, tx1 = x0 - 58, x0 + grid_w + 22
    c0, c1 = tx0 + ship_w / 2, tx1 + ship_w / 2

    def t_for(cx):
        return 0.05 + 0.70 * (cx - c0) / (c1 - c0)

    o.append('<g shape-rendering="crispEdges">')
    for ci, week in enumerate(weeks):
        cx = x0 + ci * pitch
        t = t_for(cx + cs / 2)
        if any(day[2] > 0 for day in week):
            o.append('<rect x="%g" y="88" width="3" height="%d" fill="#7dd3fc" opacity="0">'
                     '<animate attributeName="opacity" values="0;0;.7;0;0" keyTimes="0;%.4f;%.4f;%.4f;1" dur="%ds" repeatCount="indefinite"/></rect>'
                     % (cx + cs / 2 - 1.5, y0 + 7 * pitch - 88, t - 0.006, t, t + 0.014, DUR))
        for day in week:
            lvl = day[2]
            ry = y0 + day[3] * pitch
            if lvl == 0:
                o.append('<rect x="%d" y="%d" width="%d" height="%d" rx="2" fill="%s"/>' % (cx, ry, cs, cs, LEVELS[0]))
            else:
                o.append('<rect x="%d" y="%d" width="%d" height="%d" rx="2" fill="%s">'
                         '<animate attributeName="fill" values="%s;%s;%s;%s;%s;%s" keyTimes="0;%.4f;%.4f;0.93;0.98;1" dur="%ds" repeatCount="indefinite"/></rect>'
                         % (cx, ry, cs, cs, LEVELS[lvl], LEVELS[0], LEVELS[0], LEVELS[lvl], LEVELS[lvl], LEVELS[0], LEVELS[0], t, t + 0.012, DUR))
    o.append("</g>")

    # month labels
    last_month = None
    for ci, week in enumerate(weeks):
        month = week[0][0][5:7]
        if month != last_month:
            label = dt.date.fromisoformat(week[0][0]).strftime("%b").upper()
            o.append('<text x="%d" y="%d" font-family="%s" font-size="10" fill="%s">%s</text>' % (x0 + ci * pitch, y0 + 7 * pitch + 16, MONO, DIM, label))
            last_month = month

    # the ship
    o.append('<g shape-rendering="crispEdges"><g>'
             '<animateTransform attributeName="transform" type="translate" values="%d 62;%d 62;%d 62;%d 62;%d 62" keyTimes="0;0.05;0.75;0.82;1" dur="%ds" repeatCount="indefinite"/>'
             % (tx0, tx0, tx1, W + 20, W + 20, DUR))
    o.append('<g><animateTransform attributeName="transform" type="translate" values="0 0;0 -3;0 0" dur="1.4s" repeatCount="indefinite"/>%s</g></g></g>' % ship_markup())

    # legend
    lx = x0
    ly = H - 28
    o.append('<text x="%d" y="%d" font-family="%s" font-size="10" fill="%s">LESS</text>' % (lx, ly + 9, MONO, DIM))
    for i, c in enumerate(LEVELS):
        o.append('<rect x="%d" y="%d" width="11" height="11" rx="2" fill="%s"/>' % (lx + 36 + i * 15, ly, c))
    o.append('<text x="%d" y="%d" font-family="%s" font-size="10" fill="%s">MORE</text>' % (lx + 36 + 5 * 15 + 4, ly + 9, MONO, DIM))

    # right-hand panel
    px_ = 730
    blocks = [("CURRENT STREAK", "%d day%s" % (d["cur"], "" if d["cur"] == 1 else "s")),
              ("BEST STREAK", "%d day%s" % (d["best"], "" if d["best"] == 1 else "s")),
              ("CONTRIBUTIONS", "%d" % d["total"])]
    for i, (label, value) in enumerate(blocks):
        y = 92 + i * 56
        o.append('<text x="%d" y="%d" font-family="%s" font-size="11" letter-spacing="1.5" fill="%s">%s</text>' % (px_, y, MONO, DIM, label))
        o.append('<text x="%d" y="%d" font-family="%s" font-size="%d" font-weight="700" fill="%s">%s</text>' % (px_, y + 26, MONO, 22, TEXT, esc(value)))
    o.append("</svg>")
    return "".join(o)


# ---------------------------------------------------------------- main
def main():
    d = mock() if MOCK else fetch_live()
    OUT.mkdir(exist_ok=True)
    for name, fn in (("header", header), ("about", about), ("stats", stats),
                     ("projects", projects), ("activity", activity)):
        (OUT / ("%s.svg" % name)).write_text(fn(d), encoding="utf-8")
        print("wrote assets/%s.svg" % name)


if __name__ == "__main__":
    main()
