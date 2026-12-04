"""Draw the Sky Island profile banner and stats strip from live GitHub data.

Usage:  GH_TOKEN=... python scripts/generate.py
Writes assets/island.svg and assets/stats.svg. Standard library only.
"""
import base64
import datetime as dt
import json
import math
import os
import sys
import urllib.request

LOGIN = "StevenWidinata"
FEATURED = ["glitch_type", "sketchy", "xentinel", "Mewing-Academy"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = 0.8660254
INK = "#1d1b2e"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"


# ---------------------------------------------------------------- data
def gql(query, variables, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": "bearer " + token, "User-Agent": "profile-island"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


def fetch_stats(token):
    today = dt.datetime.now(dt.timezone.utc)
    jan1 = dt.datetime(today.year, 1, 1, tzinfo=dt.timezone.utc)
    repo_q = "".join(
        'r%d: repository(owner: $login, name: "%s") { defaultBranchRef { target { ... on Commit { history { totalCount } } } } }'
        % (i, name) for i, name in enumerate(FEATURED)
    )
    q = """query($login: String!, $jan1: DateTime!) {
      user(login: $login) {
        repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100) { totalCount nodes { primaryLanguage { name } } }
        year: contributionsCollection(from: $jan1) { totalCommitContributions }
        cal: contributionsCollection { contributionCalendar { weeks { contributionDays { date contributionCount } } } }
      }
      %s
    }""" % repo_q
    d = gql(q, {"login": LOGIN, "jan1": jan1.isoformat()}, token)
    u = d["user"]
    langs = {}
    for n in u["repositories"]["nodes"]:
        if n["primaryLanguage"]:
            k = n["primaryLanguage"]["name"]
            langs[k] = langs.get(k, 0) + 1
    days = [c for w in u["cal"]["contributionCalendar"]["weeks"] for c in w["contributionDays"]]
    days.sort(key=lambda c: c["date"])
    counts = [c["contributionCount"] for c in days]
    # current streak: today may still be empty, so start from yesterday in that case
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0:
        i -= 1
    streak = 0
    while i >= 0 and counts[i] > 0:
        streak += 1
        i -= 1
    commits = {}
    for i, name in enumerate(FEATURED):
        ref = d.get("r%d" % i, {}) or {}
        tgt = ((ref.get("defaultBranchRef") or {}).get("target") or {})
        commits[name] = (tgt.get("history") or {}).get("totalCount", 0)
    return {
        "repos": u["repositories"]["totalCount"],
        "commits_year": u["year"]["totalCommitContributions"],
        "streak": streak,
        "top_lang": max(langs, key=langs.get) if langs else "-",
        "commits": commits,
    }


def level(n):
    return 0 if n < 20 else 1 if n < 60 else 2 if n < 150 else 3


# ---------------------------------------------------------------- iso drawing
def hx(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def shade(c, f):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v * f))) for v in hx(c))


class Scene:
    def __init__(self, ox, oy, u):
        self.ox, self.oy, self.u = ox, oy, u
        self.out = []

    def P(self, x, y, z):
        return (self.ox + (x - y) * self.u * C, self.oy + (x + y) * self.u * 0.5 - z * self.u)

    def raw(self, t):
        self.out.append(t)

    def poly(self, ps, fill, extra=""):
        pts = " ".join("%.1f,%.1f" % p for p in ps)
        self.out.append('<polygon points="%s" fill="%s"%s/>' % (pts, fill, extra))

    def box(self, x, y, z, w, d, h, top, left=None, right=None, op=None):
        P = self.P
        left = left or shade(top, 0.8)
        right = right or shade(top, 0.64)
        ex = (' fill-opacity="%s"' % op) if op else ""
        self.poly([P(x, y + d, z), P(x + w, y + d, z), P(x + w, y + d, z + h), P(x, y + d, z + h)], left, ex)
        self.poly([P(x + w, y, z), P(x + w, y + d, z), P(x + w, y + d, z + h), P(x + w, y, z + h)], right, ex)
        self.poly([P(x, y, z + h), P(x + w, y, z + h), P(x + w, y + d, z + h), P(x, y + d, z + h)], top, ex)

    def pyr(self, x, y, z, w, d, h, color):
        P = self.P
        ap = P(x + w / 2, y + d / 2, z + h)
        self.poly([P(x, y + d, z), P(x + w, y + d, z), ap], shade(color, 0.85))
        self.poly([P(x + w, y, z), P(x + w, y + d, z), ap], shade(color, 0.68))

    def _m(self, a, b, c, d, X, Y):
        return "matrix(%.3f %.3f %.3f %.3f %.1f %.1f)" % (a, b, c, d, X, Y)

    def mL(self, x, yface, ztop):  # face y=yface; local a along +x, b downward
        X, Y = self.P(x, yface, ztop)
        return self._m(C * self.u, 0.5 * self.u, 0, self.u, X, Y)

    def mR(self, xface, yend, ztop):  # face x=xface; local a along -y, b downward
        X, Y = self.P(xface, yend, ztop)
        return self._m(C * self.u, -0.5 * self.u, 0, self.u, X, Y)

    def mT(self, x, y, z):  # top face; a along +x, b along +y
        X, Y = self.P(x, y, z)
        return self._m(C * self.u, 0.5 * self.u, -C * self.u, 0.5 * self.u, X, Y)

    def on(self, m, inner):
        self.out.append('<g transform="%s">%s</g>' % (m, inner))

    def open(self, cls):
        self.out.append('<g class="%s">' % cls)

    def close(self):
        self.out.append("</g>")

    def tag(self, x, y, z, text, dx, dy):
        X, Y = self.P(x, y, z)
        w = len(text) * 13 * 0.66 + 18
        tx, ty = X + dx, Y + dy
        self.raw('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>' % (X, Y, tx, ty, INK))
        self.raw('<rect x="%.1f" y="%.1f" width="%.1f" height="24" rx="4" fill="#fff" stroke="%s" stroke-width="2"/>' % (tx - w / 2, ty - 12, w, INK))
        self.raw('<text x="%.1f" y="%.1f" text-anchor="middle" class="b" font-size="13" fill="%s">%s</text>' % (tx, ty + 4.5, INK, text))


KEYS = ["#ffe27a", "#4cc3ff", "#ff4f7b", "#6fd36a", "#ffffff", "#ff9a3c"]


def island_svg(st, font_b64):
    lv = {k: level(v) for k, v in st["commits"].items()}
    o = Scene(410, 190, 19)
    o.raw('<rect width="820" height="500" fill="#8fd3ff"/>')
    o.raw('<circle cx="720" cy="80" r="38" fill="#ffe27a"/>')

    def cloud(x, y, z, cls):
        o.open("cloud " + cls)
        o.box(x, y, z, 2, 1.2, 0.8, "#ffffff", "#e9f3ff", "#d4e6fb")
        o.box(x + 0.6, y + 0.2, z + 0.8, 1.2, 0.8, 0.6, "#ffffff", "#e9f3ff", "#d4e6fb")
        o.box(x + 2, y + 0.3, z, 1.2, 0.9, 0.5, "#ffffff", "#e9f3ff", "#d4e6fb")
        o.close()

    cloud(9, -6, 9, "c1")
    cloud(-3, 10, -4, "c2")
    cloud(14, 4, 2, "c3")

    # island body
    o.box(5, 5, -8, 2, 2, 2, "#7b808c")
    o.box(3, 3, -6, 6, 6, 2, "#8a5a32")
    o.box(1, 1, -3.5, 10, 10, 2.5, "#a8703f")
    o.box(0, 0, -1, 12, 12, 1, "#6fd36a", "#a8703f", "#8a5a32")
    o.poly([o.P(0, 12, 0), o.P(12, 12, 0), o.P(12, 12, -0.35), o.P(0, 12, -0.35)], "#4fb84d")
    o.poly([o.P(12, 0, 0), o.P(12, 12, 0), o.P(12, 12, -0.35), o.P(12, 0, -0.35)], "#3f9d3e")

    # water: pond (xentinel), channel, river, waterfall
    o.box(7.8, 0.5, 0, 3.9, 3.9, 0.06, "#4cc3ff")
    o.box(9.3, 4.4, 0, 0.9, 0.8, 0.06, "#4cc3ff")
    o.box(8.2, 5.2, 0, 3.8, 1.1, 0.06, "#4cc3ff")
    o.box(12, 5.2, -7, 0.25, 1.1, 7, "#7fd6ff", "#5cc6ff", "#4cb3f0", op="0.92")
    o.on(o.mR(12.25, 6.3, 0), "".join(
        '<line class="fall" x1="%.2f" y1="0" x2="%.2f" y2="7" stroke="#fff" stroke-opacity="0.75" stroke-width="0.07"/>' % (a, a)
        for a in (0.22, 0.55, 0.86)))

    for px, py in [(5.6, 11), (5.8, 10), (6.1, 9), (6.3, 8)]:
        o.box(px, py, 0, 0.8, 0.7, 0.08, "#d9d4c7")

    def tree(x, y, h, c="#3faa55"):
        o.box(x + 0.35, y + 0.35, 0, 0.4, 0.4, h, "#8a5a32")
        o.box(x, y, h, 1.1, 1.1, 1.0, c)
        o.box(x + 0.25, y + 0.25, h + 1.0, 0.6, 0.6, 0.5, shade(c, 1.15))

    tree(0.4, 0.4, 1.6, "#2f9a4c")
    tree(0.6, 4.6, 1.2)

    # Mewing-Academy: school, taller with more commits
    L = lv["Mewing-Academy"]
    hs = 2.2 + 0.6 * L
    o.box(1.6, 1, 0, 4.4, 3, hs, "#fff3dc", "#f1dcb6", "#d9c095")
    rows, b = [], 0.5
    while b + 0.8 < hs - 1.35:
        rows.append(b)
        b += 1.0
    win = "".join('<rect x="%.2f" y="%.2f" width="0.6" height="0.75" fill="#5bb8ff"/>' % (a, r)
                  for r in rows for a in (0.5, 2.7, 3.6))
    o.on(o.mL(1.6, 4, hs), win + '<rect x="1.9" y="%.2f" width="0.7" height="1.2" fill="#8a5a32"/>' % (hs - 1.2))
    o.box(1.4, 0.8, hs, 4.8, 3.4, 0.4, "#ff6b5a")
    o.box(1.4, 1.5, hs + 0.4, 4.8, 2.0, 0.4, "#ff6b5a")
    o.box(1.4, 2.1, hs + 0.8, 4.8, 0.8, 0.35, "#ff6b5a")
    tt = hs + 1.15 + 1.7
    o.box(3.3, 1.8, hs + 1.15, 1.0, 1.0, 1.7, "#fff3dc", "#f1dcb6", "#d9c095")
    o.on(o.mL(3.3, 2.8, tt - 0.25), '<circle cx="0.5" cy="0.55" r="0.34" fill="#fff" stroke="%s" stroke-width="0.07"/>'
         '<path class="hand" d="M0.5 0.55 V0.3" stroke="%s" stroke-width="0.07"/><path d="M0.5 0.55 H0.68" stroke="%s" stroke-width="0.07"/>' % (INK, INK, INK))
    o.pyr(3.2, 1.7, tt, 1.2, 1.2, 0.9, "#ff6b5a")

    # xentinel: iceberg in the pond with Pip the penguin
    L = lv["xentinel"]
    h1, h2, h3 = 0.9 + 0.2 * L, 0.8 + 0.2 * L, 0.6 + 0.2 * L
    ice = ("#f2fbff", "#d3ecf8", "#b5dcef")
    o.box(8.3, 1.0, 0, 2.9, 2.8, h1, *ice)
    o.box(8.7, 1.4, h1, 2.0, 2.0, h2, *ice)
    o.box(9.1, 1.8, h1 + h2, 1.2, 1.2, h3, *ice)
    zt = h1 + h2 + h3
    o.open("bob")
    o.box(9.4, 2.15, zt, 0.6, 0.5, 0.75, INK)
    o.on(o.mL(9.4, 2.65, zt + 0.75), '<rect x="0.12" y="0.15" width="0.36" height="0.55" rx="0.12" fill="#fff"/>')
    o.box(9.45, 2.2, zt + 0.75, 0.5, 0.42, 0.42, INK)
    o.on(o.mL(9.45, 2.62, zt + 1.17), '<rect x="0.1" y="0.12" width="0.08" height="0.1" fill="#fff"/><rect x="0.32" y="0.12" width="0.08" height="0.1" fill="#fff"/>')
    o.box(9.62, 2.62, zt + 0.86, 0.16, 0.18, 0.1, "#ff9a3c")
    o.close()
    o.box(9.42, 2.55, zt, 0.22, 0.22, 0.05, "#ff9a3c")
    o.box(9.78, 2.55, zt, 0.22, 0.22, 0.05, "#ff9a3c")

    # glitch_type: claw machine, more prizes with more commits
    L = lv["glitch_type"]
    o.box(1.2, 7.2, 0, 3, 3, 1.6, "#ff4f7b")
    o.on(o.mL(1.2, 10.2, 1.6), '<rect x="0.3" y="0.3" width="1" height="0.5" rx="0.1" fill="%s"/><circle cx="2.2" cy="0.55" r="0.22" fill="#ffe27a"/>' % INK)
    prizes = [(1.5, 7.6, "#ffe27a"), (2.4, 8.4, "#4cc3ff"), (3.2, 7.5, "#6fd36a"), (1.7, 9.0, "#ffffff"), (3.0, 9.2, "#ff9a3c")]
    for px, py, c in prizes[:2 + L]:
        o.box(px, py, 1.6, 0.6, 0.6, 0.6, c)
    o.box(1.2, 7.2, 1.6, 3, 3, 2.4, "#bff0ff", "#a6e6ff", "#8fdcff", op="0.45")
    o.box(2.65, 8.65, 3.0, 0.1, 0.1, 1.0, INK)
    o.box(2.4, 8.4, 2.8, 0.6, 0.6, 0.2, "#ffe27a")
    o.box(1.1, 7.1, 4.0, 3.2, 3.2, 0.8, "#ff4f7b")
    o.on(o.mL(1.1, 10.3, 4.8), '<text x="1.6" y="0.6" text-anchor="middle" class="b" font-size="0.48" fill="#fff">TYPE!</text>')

    # Shift the pangolin (keycap scales) at a keyboard
    o.box(5.4, 6.4, 0, 0.8, 0.6, 0.35, "#8a5a32")
    o.box(6.0, 6.2, 0, 1.7, 1.0, 0.9, "#b07a4b")
    k = 0
    for i in range(3):
        for j in range(2):
            if k == 3:
                o.open("tap")
            o.box(6.1 + i * 0.52, 6.28 + j * 0.46, 0.9, 0.42, 0.38, 0.16, KEYS[k % 6])
            if k == 3:
                o.close()
            k += 1
    o.box(7.7, 6.4, 0.1, 0.7, 0.6, 0.6, "#c99363")
    o.on(o.mR(8.4, 7.0, 0.7), '<rect x="0.12" y="0.05" width="0.12" height="0.14" fill="%s"/>' % INK)
    o.box(8.6, 6.1, 0, 0.6, 1.3, 0.14, "#2b2a3a")
    for i in range(3):
        o.box(8.67, 6.2 + i * 0.38, 0.14, 0.45, 0.3, 0.08, "#e9e6f5")

    # sketchy: paper doodle + giant pencil, longer with more commits
    L = lv["sketchy"]
    lp = 2.4 + 0.7 * L
    o.box(7.2, 9.4, 0, 2.6, 1.8, 0.05, "#ffffff")
    o.on(o.mT(7.2, 9.4, 0.05), '<path d="M0.3 0.9 q0.4 -0.7 0.8 0 t0.8 0 t0.6 -0.2" stroke="#ff4f7b" stroke-width="0.09" fill="none"/>'
         '<circle cx="2.1" cy="1.3" r="0.22" fill="none" stroke="#4cc3ff" stroke-width="0.08"/>')
    o.box(9.6, 8.2, 0, 1, 1, 0.5, "#ff8fb1")
    o.box(9.6, 8.2, 0.5, 1, 1, 0.3, "#c7ccd6")
    o.box(9.6, 8.2, 0.8, 1, 1, lp, "#ffc23a")
    o.pyr(9.6, 8.2, 0.8 + lp, 1, 1, 0.9, "#f2c89a")
    o.pyr(9.93, 8.53, 0.8 + lp + 0.6, 0.34, 0.34, 0.3, "#2b2a3a")
    tree(10.4, 10.3, 1.0)
    tree(0.3, 10.6, 0.8, "#2f9a4c")

    o.tag(3.8, 1.5, tt + 0.95, "MEWING-ACADEMY LV%d" % (lv["Mewing-Academy"] + 1), -150, -6)
    o.tag(9.7, 2.4, zt + 1.3, "XENTINEL LV%d" % (lv["xentinel"] + 1), 80, -26)
    o.tag(1.1, 8.7, 4.8, "GLITCH_TYPE LV%d" % (lv["glitch_type"] + 1), -96, -30)
    o.tag(10.1, 8.7, 0.8 + lp + 0.9, "SKETCHY LV%d" % (lv["sketchy"] + 1), 150, 40)

    title = (
        '<text x="28" y="62" class="b" font-size="40" fill="#fff">STEVEN WIDINATA</text>'
        '<text x="24" y="58" class="b" font-size="40" fill="%s">STEVEN WIDINATA</text>'
        '<text x="26" y="84" font-family="%s" font-size="13" fill="%s">student developer · games, AI tools and small web things</text>'
        % (INK, MONO, INK))
    return wrap(820, 500, "Steven Widinata's floating voxel island. Each building is a repo: glitch_type, sketchy, xentinel, Mewing-Academy.",
                font_b64, "\n".join(o.out) + title)


def stats_svg(st, font_b64):
    cells = [(str(st["repos"]), "public repos"), (str(st["commits_year"]), "commits this year"),
             ("%dd" % st["streak"], "current streak"), (st["top_lang"].upper(), "top language")]
    w = 820 / 4
    parts = ['<rect x="1" y="1" width="818" height="78" rx="12" fill="#fff" stroke="%s" stroke-width="2"/>' % INK]
    for i, (v, l) in enumerate(cells):
        x = i * w
        if i:
            parts.append('<line x1="%.1f" y1="1" x2="%.1f" y2="79" stroke="%s" stroke-width="2"/>' % (x, x, INK))
        size = 26 if len(v) <= 8 else 18
        parts.append('<text x="%.1f" y="40" class="b" font-size="%d" fill="#ff4f7b">%s</text>' % (x + 18, size, v))
        parts.append('<text x="%.1f" y="62" font-family="%s" font-size="12" fill="%s">%s</text>' % (x + 18, MONO, INK, l))
    return wrap(820, 80, "GitHub stats: %s public repos, %s commits this year, %d day streak, top language %s."
                % (st["repos"], st["commits_year"], st["streak"], st["top_lang"]), font_b64, "".join(parts), animate=False)


def wrap(w, h, label, font_b64, body, animate=True):
    css = "@font-face{font-family:'BungeeSub';src:url(data:font/woff;base64,%s) format('woff');}.b{font-family:'BungeeSub',Impact,sans-serif}" % font_b64
    if animate:
        css += (
            ".cloud{animation:drift 16s ease-in-out infinite alternate}.c2{animation-duration:22s}.c3{animation-duration:19s;animation-direction:alternate-reverse}"
            "@keyframes drift{from{transform:translateX(-12px)}to{transform:translateX(12px)}}"
            ".fall{stroke-dasharray:0.35 0.5;animation:flow 1s linear infinite}@keyframes flow{to{stroke-dashoffset:-0.85}}"
            ".bob{animation:bob 2.6s ease-in-out infinite alternate}@keyframes bob{to{transform:translateY(-2px)}}"
            ".tap{animation:tap 1.4s steps(1) infinite}@keyframes tap{0%{transform:none}50%{transform:translateY(1.5px)}}"
            "@media (prefers-reduced-motion:reduce){.cloud,.fall,.bob,.tap{animation:none}}"
        )
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-label="%s">'
            '<title>%s</title><style>%s</style>%s</svg>\n' % (w, h, w, h, label, label, css, body))


def main():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Set GH_TOKEN (or GITHUB_TOKEN) to read stats from the GitHub API.")
    st = fetch_stats(token)
    with open(os.path.join(ROOT, "fonts", "bungee-subset.woff"), "rb") as f:
        font = base64.b64encode(f.read()).decode()
    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
    for name, svg in (("island.svg", island_svg(st, font)), ("stats.svg", stats_svg(st, font))):
        with open(os.path.join(ROOT, "assets", name), "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
    print(json.dumps(st))


if __name__ == "__main__":
    main()
