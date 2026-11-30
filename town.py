"""Turn a GitHub contribution calendar into an animated pixel neighborhood SVG.

Every contribution day becomes a house (busier day = bigger house). A little
builder walks down the street and builds them, with a needs panel on top.

Usage: python3 town.py <github-user> [output.svg]
Env:   GITHUB_TOKEN (optional, uses the GraphQL API), DEMO=1 (random data)
"""
import datetime
import json
import os
import random
import re
import sys
import urllib.request

USER = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GITHUB_USER", "")
OUT = sys.argv[2] if len(sys.argv) > 2 else "dist/town.svg"

LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


# ------------------------------------------------------------------ data
# Each cell is (week column, weekday row, level 0-4, contribution count).
def http(url, body=None, token=None):
    headers = {"User-Agent": "pixel-town"}
    if token:
        headers["Authorization"] = f"bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers)
    return urllib.request.urlopen(req, timeout=30).read().decode()


def graphql(token, query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    data = json.loads(http("https://api.github.com/graphql", body, token))
    if "errors" in data:
        raise RuntimeError(data["errors"])
    return data["data"]["user"]


def load_graphql(token):
    user = graphql(token, """query($login: String!) { user(login: $login) {
      contributionsCollection { contributionYears contributionCalendar {
        weeks { contributionDays { contributionCount contributionLevel weekday } } } } } }""",
                   {"login": USER})
    coll = user["contributionsCollection"]
    cells = [(col, d["weekday"], LEVELS[d["contributionLevel"]], d["contributionCount"])
             for col, week in enumerate(coll["contributionCalendar"]["weeks"])
             for d in week["contributionDays"]]
    years = coll["contributionYears"]
    fields = " ".join(
        f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y}-12-31T23:59:59Z")'
        " { contributionCalendar { totalContributions } }" for y in years)
    per_year = graphql(token, f"query($login: String!) {{ user(login: $login) {{ {fields} }} }}",
                       {"login": USER})
    total = sum(v["contributionCalendar"]["totalContributions"] for v in per_year.values())
    return cells, total, min(years)


def parse_calendar(page):
    counts = {}
    for target, text in re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]*)', page):
        m = re.match(r"\s*(\d+) contribution", text)
        counts[target] = int(m.group(1)) if m else 0
    cells = []
    for td in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", page):
        cid = re.search(r'id="(contribution-day-component-(\d+)-(\d+))"', td)
        lvl = re.search(r'data-level="(\d)"', td)
        if cid and lvl:
            cells.append((int(cid.group(3)), int(cid.group(2)), int(lvl.group(1)),
                          counts.get(cid.group(1), 0)))
    return cells


def load_public():
    cells = parse_calendar(http(f"https://github.com/users/{USER}/contributions"))
    if not cells:
        raise RuntimeError("could not read the contribution calendar")
    first = int(json.loads(http(f"https://api.github.com/users/{USER}"))["created_at"][:4])
    total = 0
    for y in range(first, datetime.date.today().year + 1):
        page = http(f"https://github.com/users/{USER}/contributions?from={y}-01-01&to={y}-12-31")
        total += sum(c[3] for c in parse_calendar(page))
    return cells, total, first


def load_demo():
    rnd = random.Random(7)
    cells = []
    for col in range(53):
        for row in range(7):
            lvl = rnd.choice([0, 0, 0, 1, 1, 2, 2, 3, 4])
            cells.append((col, row, lvl, lvl * 3))
    return cells, 1234, 2021


def load():
    if os.environ.get("DEMO"):
        return load_demo()
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        try:
            return load_graphql(token)
        except Exception as exc:
            print(f"GraphQL failed ({exc}); using the public page", file=sys.stderr)
    return load_public()


def life_stats(cells):
    days = [c[3] for c in sorted(cells, key=lambda c: (c[0], c[1]))]
    last7 = days[-7:]
    week = sum(last7)
    active = sum(1 for n in last7 if n)
    cols = max(c[0] for c in cells) + 1
    best_week = max(sum(c[3] for c in cells if c[0] == col) for col in range(cols)) or 1
    streak, rest = 0, days[:-1] if days and days[-1] == 0 else days  # today may not be over
    for n in reversed(rest):
        if not n:
            break
        streak += 1
    code = 0 if not week else max(0.12, min(1, week / best_week))
    coffee = min(1, 0.15 + 0.85 * active / 7)
    sleep = max(0.1, 1 - 0.85 * active / 7)
    mood = ("In the zone" if code >= 0.66 else "Productive" if code >= 0.33
            else "Warming up" if code > 0 else "Recharging")
    return {"coffee": coffee, "code": code, "sleep": sleep, "mood": mood,
            "streak": streak, "week": week}


# ------------------------------------------------------------------ drawing
PITCH, CELL, MX = 14, 12, 26
HUD_H, TOWN_Y = 44, 104
FONT = "font-family=\"'Courier New',Courier,monospace\" font-weight=\"700\""
ROOFS = ["#d1495b", "#3d6fb6", "#2f9e6e", "#7b4bb7", "#e8862a"]
WALLS = ["#f4e1c1", "#f7f1e3", "#e9c9a1", "#dfe7f2"]


def r(x, y, w, h, fill):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>'


def pixels(rows, palette, size=2, ox=0, oy=0):
    return "".join(r(ox + x * size, oy + y * size, size, size, palette[ch])
                   for y, row in enumerate(rows) for x, ch in enumerate(row) if ch in palette)


def house(level, roof, wall):
    door, win, lit = "#7a4a2a", "#9ad1ff", "#ffd85e"
    if level == 1:  # tiny cabin
        return (r(2, 6, 8, 6, wall) + r(1, 4, 10, 2, roof) + r(3, 2, 6, 2, roof)
                + r(5, 9, 2, 3, door))
    if level == 2:  # small house
        return (r(1, 5, 10, 7, wall) + r(0, 3, 12, 2, roof) + r(2, 1, 8, 2, roof)
                + r(5, 8, 2, 4, door) + r(2, 7, 2, 2, win) + r(8, 7, 2, 2, win))
    if level == 3:  # house with a smoking chimney
        smoke = (f'<g class="smoke">{r(8, -5, 2, 2, "#d9dde3")}</g>'
                 f'<g class="smoke" style="animation-delay:-1s">{r(9, -5, 2, 2, "#d9dde3")}</g>')
        return (smoke + r(8, -2, 2, 4, "#8c5a3c") + r(1, 4, 10, 8, wall) + r(0, 2, 12, 2, roof)
                + r(2, 0, 8, 2, roof) + r(5, 8, 2, 4, door) + r(2, 6, 2, 2, win)
                + r(8, 6, 2, 2, win))
    # two-storey house with lit windows
    return (r(1, 1, 10, 11, wall) + r(0, -1, 12, 2, roof) + r(2, -3, 8, 2, roof)
            + r(2, 3, 2, 2, lit) + r(8, 3, 2, 2, lit) + r(2, 7, 2, 2, lit) + r(8, 7, 2, 2, lit)
            + r(5, 8, 2, 4, door) + r(5, 3, 2, 2, win))


def tree():
    return r(5, 8, 2, 4, "#7a4a2a") + r(2, 2, 8, 6, "#3f8a2b") + r(3, 1, 6, 1, "#4f9e38") + r(3, 3, 2, 2, "#5cb043")


BUILDER = [  # long hair, pink bow
    "..hhhh..",
    ".hhhhbbh",
    "hhsssbhh",
    "hsessesh",
    "hcssssch",
    "hhsmmshh",
    "hhpppphh",
    "hppwwpph",
    "spppppps",
]
LEGS_A = [".jjjjjj.", ".ss..ss.", ".kk..kk."]  # skirt, legs, shoes
LEGS_B = [".jjjjjj.", "..ssss..", "..kkkk.."]
PAL = {"h": "#4a2c1a", "s": "#f2c29b", "e": "#2b1d14", "p": "#8e6bd6", "w": "#ffffff",
       "j": "#d1495b", "k": "#222222", "b": "#ff6fa5", "c": "#f59ca9", "m": "#c2415a"}

ICONS = [  # thought-bubble icons, drawn in a 12x10 box
    r(2, 4, 6, 5, "#8c5a3c") + r(8, 5, 2, 3, "#8c5a3c") + r(3, 1, 1, 2, "#b0b7c3") + r(6, 0, 1, 2, "#b0b7c3"),
    r(2, 1, 8, 6, "#3b4252") + r(3, 2, 6, 4, "#5bc0f8") + r(1, 7, 10, 2, "#9aa5b1"),
    r(4, 3, 4, 6, "#d1495b") + r(5, 1, 2, 2, "#222222") + r(2, 4, 2, 1, "#222222")
    + r(8, 4, 2, 1, "#222222") + r(2, 7, 2, 1, "#222222") + r(8, 7, 2, 1, "#222222"),
    r(3, 1, 6, 5, "#ffd85e") + r(4, 6, 4, 1, "#ffd85e") + r(4, 7, 4, 2, "#9aa5b1") + r(4, 2, 1, 2, "#ffffff"),
]


def car(body, window):
    return (r(0, 3, 18, 5, body) + r(4, 0, 8, 3, body) + r(5, 1, 3, 2, window) + r(9, 1, 2, 2, window)
            + r(0, 4, 1, 2, "#ffd85e") + r(2, 8, 4, 2, "#222222") + r(12, 8, 4, 2, "#222222"))


def build_svg(cells, total, since):
    cols = max(c[0] for c in cells) + 1
    W = MX * 2 + cols * PITCH - 2
    H = TOWN_Y + 7 * PITCH + 34
    stats = life_stats(cells)

    T, enter, step = 12.0, 0.8, 0.13
    walk = cols * step
    exit_t = enter + walk
    feet = TOWN_Y - 14
    top = feet - 24
    x0, x1 = MX + 6 - 8, MX + 6 - 8 + cols * PITCH
    pct = lambda t: round(t / T * 100, 3)

    css = [
        f"@keyframes walk{{0%{{transform:translate(-30px,{top}px)}}"
        f"{pct(enter)}%{{transform:translate({x0}px,{top}px)}}"
        f"{pct(exit_t)}%{{transform:translate({x1}px,{top}px)}}"
        f"{pct(exit_t + 0.8)}%,100%{{transform:translate({W + 30}px,{top}px)}}}}",
        f".builder{{animation:walk {T}s linear infinite}}",
        "@keyframes fa{0%,49%{opacity:1}50%,100%{opacity:0}}",
        "@keyframes fb{0%,49%{opacity:0}50%,100%{opacity:1}}",
        ".la{animation:fa .28s infinite}.lb{animation:fb .28s infinite}",
        "@keyframes swing{from{transform:rotate(0deg)}to{transform:rotate(45deg)}}",
        ".hammer{transform-box:fill-box;transform-origin:50% 100%;animation:swing .3s ease-in-out infinite alternate}",
        ".k{transform-box:fill-box;transform-origin:50% 100%;transform:scale(0)}",
        "@keyframes smoke{0%{transform:translateY(0);opacity:.9}100%{transform:translateY(-7px);opacity:0}}",
        ".smoke{animation:smoke 2s linear infinite}",
        "@keyframes drive{from{transform:translateX(%spx)}to{transform:translateX(-40px)}}" % (W + 20),
        ".car{animation:drive 9s linear infinite}",
        "@keyframes fill{0%{transform:scaleX(0)}8%,100%{transform:scaleX(1)}}",
        f".bar{{transform-box:fill-box;transform-origin:0 50%;animation:fill {T}s ease-out infinite}}",
        "@keyframes blink{0%,100%{opacity:1}50%{opacity:.35}}",
        ".low{animation:blink 1s ease-in-out infinite}",
    ]
    for i in range(4):  # thought bubble cycles through its icons
        a, b = i * 25, (i + 1) * 25
        css.append(f"@keyframes ic{i}{{0%,100%{{opacity:0}}{a}%,{b - 0.01}%{{opacity:1}}"
                   f"{b}%{{opacity:0}}}}.ic{i}{{opacity:0;animation:ic{i} 6s steps(1) infinite}}"
                   if i else
                   "@keyframes ic0{0%,24.99%{opacity:1}25%,100%{opacity:0}}"
                   ".ic0{animation:ic0 6s steps(1) infinite}")
    for c in range(cols):
        p = pct(enter + c * PITCH / (cols * PITCH) * walk)
        css.append(
            f"@keyframes g{c}{{0%,{p}%{{transform:scale(0)}}{round(p + 1.2, 3)}%{{transform:scale(1.25)}}"
            f"{round(p + 2.2, 3)}%,94%{{transform:scale(1)}}98%,100%{{transform:scale(0)}}}}"
            f".g{c}{{animation:g{c} {T}s ease-out infinite}}"
            f"@keyframes d{c}{{0%,{p}%,{round(p + 3, 3)}%,100%{{opacity:0}}{round(p + 0.6, 3)}%{{opacity:1}}}}"
            f".d{c}{{opacity:0;animation:d{c} {T}s linear infinite}}"
        )

    parts = [r(0, 0, W, H, "#7cc36b")]

    # needs panel
    parts.append(r(0, 0, W, HUD_H, "#1d2840") + r(0, HUD_H - 2, W, 2, "#2d3b5c"))
    needs = [("COFFEE", stats["coffee"]), ("CODE", stats["code"]), ("SLEEP", stats["sleep"])]
    for i, (label, value) in enumerate(needs):
        x = MX + i * 112
        color = "#5ad36b" if value >= 0.6 else "#f2c94c" if value >= 0.3 else "#eb5757"
        blink = ' class="low"' if value < 0.3 else ""
        parts.append(f'<text x="{x}" y="17" {FONT} font-size="10" fill="#e8edf7">{label}</text>')
        parts.append(r(x, 23, 92, 10, "#0f1626") + r(x + 1, 24, 90, 8, "#283654"))
        parts.append(f'<g{blink}><g class="bar">{r(x + 1, 24, max(2, round(90 * value)), 8, color)}</g></g>')
    right = W - MX
    parts.append(f'<text x="{right}" y="18" text-anchor="end" {FONT} font-size="11" '
                 f'fill="#ffd85e">Mood: {stats["mood"]}</text>')
    parts.append(f'<text x="{right}" y="34" text-anchor="end" {FONT} font-size="10" fill="#b8c4dc">'
                 f'Streak: {stats["streak"]} days · This week: {stats["week"]}</text>')

    # street: sidewalk, asphalt with lane marks, sidewalk
    sy = HUD_H
    parts.append(r(0, sy, W, 6, "#c9ced6") + r(0, sy + 6, W, 30, "#4a4f57")
                 + r(0, sy + 36, W, TOWN_Y - 6 - sy - 36, "#c9ced6"))
    for x in range(6, W, 24):
        parts.append(r(x, sy + 20, 12, 2, "#f2f2f2"))
    for x in range(10, W, 64):  # street lamps
        parts.append(r(x, sy + 37, 2, 10, "#5c6370") + r(x - 1, sy + 36, 4, 2, "#ffd85e"))
    parts.append(f'<g transform="translate(0,{sy + 8})"><g class="car">{car("#e63946", "#a8dadc")}</g></g>')
    parts.append(f'<g transform="translate(0,{sy + 8})"><g class="car" style="animation-delay:-5s">'
                 f'{car("#2a9d8f", "#d8f3f0")}</g></g>')

    # town blocks: road-grey frame, grass lots, trees, foundations, houses
    parts.append(r(MX - 6, TOWN_Y - 6, cols * PITCH + 10, 7 * PITCH + 10, "#8e959e"))
    houses, built = [], 0
    for col, row, lvl, _ in cells:
        x, y = MX + col * PITCH, TOWN_Y + row * PITCH
        rnd = random.Random(col * 7 + row)
        parts.append(r(x, y, CELL, CELL, "#79c267") + r(x, y, CELL, 1, "#8fd27b"))
        if not lvl:
            roll = rnd.random()
            if roll < 0.16:
                parts.append(f'<g transform="translate({x},{y})">{tree()}</g>')
            elif roll < 0.26:
                parts.append(r(x + 3, y + 7, 2, 2, rnd.choice(["#ffffff", "#ff8fab", "#ffd85e"])))
            continue
        built += 1
        parts.append(r(x + 1, y + 10, 10, 2, "#b8bec6"))  # foundation waiting for a house
        houses.append(
            f'<g class="k g{col}"><g transform="translate({x},{y})">'
            f'{house(lvl, rnd.choice(ROOFS), rnd.choice(WALLS))}</g></g>'
            f'<g class="d{col}">{r(x - 2, y + 9, 3, 3, "#e3e6ea")}{r(x + 11, y + 8, 3, 3, "#e3e6ea")}</g>'
        )
    parts.extend(houses)

    # the builder, with a hammer and a thought bubble
    body = pixels(BUILDER, PAL)
    legs = (f'<g transform="translate(0,18)"><g class="la">{pixels(LEGS_A, PAL)}</g>'
            f'<g class="lb">{pixels(LEGS_B, PAL)}</g></g>')
    hammer = f'<g class="hammer">{r(16, 10, 2, 8, "#8c5a3c")}{r(15, 8, 5, 3, "#9aa5b1")}</g>'
    bubble = (r(-4, -22, 20, 14, "#ffffff") + r(-5, -21, 22, 12, "#ffffff")
              + r(2, -7, 3, 3, "#ffffff") + r(0, -3, 2, 2, "#ffffff"))
    icons = "".join(f'<g class="ic{i}" transform="translate(0,-20)">{icon}</g>'
                    for i, icon in enumerate(ICONS))
    parts.append(f'<g class="builder">{bubble}{icons}{body}{legs}{hammer}</g>')

    # caption
    text = f"{total} contributions since {since} · {built} houses built in the last year"
    ty = H - 11
    parts.append(f'<text x="{W / 2 + 1}" y="{ty + 1}" text-anchor="middle" {FONT} font-size="13" '
                 f'fill="#3e6b2e">{text}</text>')
    parts.append(f'<text x="{W / 2}" y="{ty}" text-anchor="middle" {FONT} font-size="13" '
                 f'fill="#fff8dc">{text}</text>')

    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
            f'shape-rendering="crispEdges" role="img" aria-labelledby="t">'
            f'<title id="t">{USER} contribution neighborhood</title>'
            f'<style>{"".join(css)}</style>{"".join(parts)}</svg>')


def main():
    if not USER:
        sys.exit("usage: python3 town.py <github-user> [output.svg]")
    cells, total, since = load()
    svg = build_svg(cells, total, since)
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"wrote {OUT} ({len(svg) // 1024} KB, {len(cells)} days, "
          f"{total} contributions since {since}, {life_stats(cells)})")


if __name__ == "__main__":
    main()
