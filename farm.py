"""Turn a GitHub contribution calendar into an animated pixel-farm SVG.

Usage: python3 farm.py <github-user> [output.svg]
Env:   GITHUB_TOKEN (optional, uses the GraphQL API), DEMO=1 (random data)
"""
import json
import math
import os
import random
import re
import sys
import urllib.request

USER = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GITHUB_USER", "")
OUT = sys.argv[2] if len(sys.argv) > 2 else "dist/farm.svg"

LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}


# ---------------------------------------------------------------- data
def fetch_graphql(token):
    query = """query($login: String!) { user(login: $login) {
      contributionsCollection { contributionCalendar { totalContributions
        weeks { contributionDays { contributionCount contributionLevel weekday } } } } } }"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": {"login": USER}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "pixel-farm"},
    )
    data = json.load(urllib.request.urlopen(req, timeout=30))
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    cells = []
    for col, week in enumerate(cal["weeks"]):
        for day in week["contributionDays"]:
            cells.append((col, day["weekday"], LEVELS[day["contributionLevel"]]))
    return cells, cal["totalContributions"]


def fetch_public_page():
    req = urllib.request.Request(
        f"https://github.com/users/{USER}/contributions",
        headers={"User-Agent": "pixel-farm"},
    )
    page = urllib.request.urlopen(req, timeout=30).read().decode()
    counts = {}
    for target, text in re.findall(r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]*)', page):
        m = re.match(r"\s*(\d+) contribution", text)
        counts[target] = int(m.group(1)) if m else 0
    cells, total = [], 0
    for td in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", page):
        cid = re.search(r'id="contribution-day-component-(\d+)-(\d+)"', td)
        lvl = re.search(r'data-level="(\d)"', td)
        if not cid or not lvl:
            continue
        row, col = int(cid.group(1)), int(cid.group(2))
        cells.append((col, row, int(lvl.group(1))))
        total += counts.get(cid.group(0)[4:-1], 0)
    if not cells:
        raise RuntimeError("could not read the contribution calendar")
    return cells, total


def graphql(token, query, variables=None):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "pixel-farm"},
    )
    data = json.load(urllib.request.urlopen(req, timeout=30))
    if "errors" in data:
        raise RuntimeError(data["errors"])
    return data["data"]


def all_time_graphql(token):
    """Sum every contribution year since the account was created."""
    years = graphql(token, """query($login: String!) { user(login: $login) {
      contributionsCollection { contributionYears } } }""", {"login": USER})
    years = years["user"]["contributionsCollection"]["contributionYears"]
    fields = " ".join(
        f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y}-12-31T23:59:59Z")'
        " { contributionCalendar { totalContributions } }"
        for y in years
    )
    data = graphql(token, f'query($login: String!) {{ user(login: $login) {{ {fields} }} }}',
                   {"login": USER})["user"]
    total = sum(v["contributionCalendar"]["totalContributions"] for v in data.values())
    return total, min(years)


def all_time_public():
    req = urllib.request.Request(f"https://api.github.com/users/{USER}",
                                 headers={"User-Agent": "pixel-farm"})
    first = int(json.load(urllib.request.urlopen(req, timeout=30))["created_at"][:4])
    total, this_year = 0, int(__import__("datetime").date.today().year)
    for y in range(first, this_year + 1):
        req = urllib.request.Request(
            f"https://github.com/users/{USER}/contributions?from={y}-01-01&to={y}-12-31",
            headers={"User-Agent": "pixel-farm"},
        )
        page = urllib.request.urlopen(req, timeout=30).read().decode()
        total += sum(int(n) for n in re.findall(r"<tool-tip[^>]*>(\d+) contribution", page))
    return total, first


def demo_data():
    rnd = random.Random(7)
    cells = []
    for col in range(53):
        for row in range(7):
            cells.append((col, row, rnd.choice([0, 0, 0, 1, 1, 2, 2, 3, 4])))
    return cells, 1234, 2021


def load():
    """Return (last-year calendar cells, all-time total, first year)."""
    if os.environ.get("DEMO"):
        return demo_data()
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        try:
            cells, _ = fetch_graphql(token)
            return (cells, *all_time_graphql(token))
        except Exception as exc:  # fall back to the public page
            print(f"GraphQL failed ({exc}); using the public page", file=sys.stderr)
    cells, _ = fetch_public_page()
    return (cells, *all_time_public())


# ---------------------------------------------------------------- drawing
PITCH, CELL, MX = 14, 12, 26
SKY_H, FIELD_Y = 58, 100


def r(x, y, w, h, fill, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"{extra}/>'


def pixels(rows, palette, size):
    out = []
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in palette:
                out.append(r(x * size, y * size, size, size, palette[ch]))
    return "".join(out)


def crop(level):
    g, dg, lg = "#5fae3e", "#3f8a2b", "#86d05a"
    if level == 1:  # sprout
        return r(5, 7, 2, 5, g) + r(3, 5, 2, 2, lg) + r(7, 4, 2, 2, lg)
    if level == 2:  # leafy plant
        return (r(5, 5, 2, 7, dg) + r(1, 6, 4, 3, g) + r(7, 4, 4, 3, g)
                + r(3, 2, 6, 3, lg) + r(2, 7, 2, 1, lg))
    if level == 3:  # wheat
        return ('<g class="sway">'
                + r(2, 4, 1, 8, "#b8901f") + r(5, 2, 2, 10, "#b8901f") + r(9, 4, 1, 8, "#b8901f")
                + r(1, 1, 3, 4, "#ecc94b") + r(4, -2, 4, 5, "#f2d466") + r(8, 1, 3, 4, "#ecc94b")
                + "</g>")
    # pumpkin
    return (r(1, 4, 10, 8, "#e8862a") + r(4, 4, 1, 8, "#c96b1c") + r(7, 4, 1, 8, "#c96b1c")
            + r(2, 5, 2, 2, "#f6a94e") + r(5, 1, 2, 4, "#4a7a2a") + r(7, 1, 3, 2, g))


FARMER = [
    "..hhhh..",
    ".hhhhhh.",
    "HHHHHHHH",
    ".ssssss.",
    ".ssesse.",
    ".ssssss.",
    "rrbbbbrr",
    "srbbbbrs",
    ".bbbbbb.",
]
LEGS_A = [".bb..bb.", ".bb..bb.", ".oo..oo."]
LEGS_B = ["..bbbb..", "..bbbb..", "..oooo.."]
FARMER_PAL = {"h": "#e9c46a", "H": "#c99a3b", "s": "#f2c29b", "e": "#3b2a20",
              "r": "#d1495b", "b": "#3d6fb6", "o": "#6b4226"}


def build_svg(cells, total, since):
    cols = max(c for c, _, _ in cells) + 1
    W = MX * 2 + cols * PITCH - 2
    H = FIELD_Y + 7 * PITCH + 44
    rnd = random.Random(42)

    # timeline (seconds)
    T, enter, step = 18.0, 1.2, 0.2
    walk = cols * step
    exit_t = enter + walk
    spout = 27  # watering-can spout offset from farmer's left edge
    x_start, x_end = MX - spout, MX - spout + cols * PITCH
    pct = lambda t: round(t / T * 100, 3)

    css = [
        "@keyframes walk{"
        f"0%{{transform:translate(-40px,{SKY_H + 8}px)}}"
        f"{pct(enter)}%{{transform:translate({x_start}px,{SKY_H + 8}px)}}"
        f"{pct(exit_t)}%{{transform:translate({x_end}px,{SKY_H + 8}px)}}"
        f"{pct(exit_t + 1.2)}%,100%{{transform:translate({W + 30}px,{SKY_H + 8}px)}}}}",
        ".farmer{animation:walk %ss linear infinite}" % T,
        "@keyframes fa{0%,49%{opacity:1}50%,100%{opacity:0}}",
        "@keyframes fb{0%,49%{opacity:0}50%,100%{opacity:1}}",
        ".la{animation:fa .4s infinite}.lb{animation:fb .4s infinite}",
        "@keyframes drip{0%{transform:translateY(0);opacity:1}100%{transform:translateY(12px);opacity:0}}",
        ".drop{animation:drip .5s linear infinite}",
        "@keyframes sway{from{transform:rotate(-5deg)}to{transform:rotate(5deg)}}",
        ".sway{transform-box:fill-box;transform-origin:50% 100%;"
        "animation:sway 1.6s ease-in-out infinite alternate}",
        ".k{transform-box:fill-box;transform-origin:50% 100%;transform:scale(0)}",
        "@keyframes drift{from{transform:translateX(-120px)}to{transform:translateX(%spx)}}" % (W + 40),
        ".cloud{animation:drift 70s linear infinite}",
        "@keyframes twinkle{0%,100%{opacity:.2}50%{opacity:1}}",
        ".spark{animation:twinkle 1.4s ease-in-out infinite}",
    ]
    for c in range(cols):
        t = enter + (c * PITCH + 6) / (cols * PITCH) * walk
        p = pct(t)
        css.append(
            f"@keyframes g{c}{{0%,{p}%{{transform:scale(0)}}{round(p + 1.2, 3)}%{{transform:scale(1.3)}}"
            f"{round(p + 2.2, 3)}%,94%{{transform:scale(1)}}98%,100%{{transform:scale(0)}}}}"
            f".g{c}{{animation:g{c} {T}s ease-out infinite}}"
        )

    parts = []
    # sky, sun, clouds
    parts.append('<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
                 '<stop offset="0" stop-color="#7ec8f0"/><stop offset="1" stop-color="#c5ecff"/>'
                 '</linearGradient>')
    parts.append(r(0, 0, W, SKY_H, "url(#sky)"))
    sx, sy = W - 70, 10
    for dy, (dx, w) in enumerate([(4, 8), (2, 12), (0, 16), (0, 16), (0, 16), (2, 12), (4, 8)]):
        parts.append(r(sx + dx * 1, sy + dy * 2 + 2, w, 2, "#ffd85e"))
    for i, (cx, cy, delay) in enumerate([(0, 12, 0), (0, 26, -35), (0, 8, -55)]):
        cloud = (r(cx + 6, cy, 18, 4, "#ffffff") + r(cx, cy + 4, 34, 6, "#ffffff")
                 + r(cx + 4, cy + 10, 24, 2, "#e3f4ff"))
        parts.append(f'<g class="cloud" style="animation-delay:{delay}s">{cloud}</g>')
    # hills
    for x in range(0, W, 6):
        h = 16 + 7 * math.sin(x / 70) + 4 * math.sin(x / 23 + 1)
        parts.append(r(x, round(SKY_H - h), 6, round(h), "#86c06c"))
    for x in range(0, W, 6):
        h = 8 + 5 * math.sin(x / 45 + 2) + 2 * math.sin(x / 13)
        parts.append(r(x, round(SKY_H - h), 6, round(h), "#6aab55"))
    # grass band + fence + path
    parts.append(r(0, SKY_H, W, H - SKY_H, "#7bbf55"))
    for x in range(4, W, 28):
        parts.append(r(x, SKY_H + 2, 4, 14, "#9c6b3f") + r(x, SKY_H + 2, 4, 2, "#b98450"))
    parts.append(r(0, SKY_H + 5, W, 3, "#b98450") + r(0, SKY_H + 11, W, 3, "#9c6b3f"))
    parts.append(r(0, SKY_H + 18, W, 18, "#d9b77e") + r(0, SKY_H + 18, W, 2, "#c4a066"))
    for _ in range(W // 18):
        parts.append(r(rnd.randrange(W), SKY_H + 21 + rnd.randrange(12), 2, 2, "#c4a066"))
    # field frame
    fx0, fy0 = MX - 6, FIELD_Y - 6
    parts.append(r(fx0, fy0, cols * PITCH + 10, 7 * PITCH + 10, "#6e4527"))
    # tiles + seeds
    crops = []
    for col, row, lvl in cells:
        x, y = MX + col * PITCH, FIELD_Y + row * PITCH
        parts.append(r(x, y, CELL, CELL, "#9a6639") + r(x, y + 4, CELL, 1, "#87562e")
                     + r(x, y + 8, CELL, 1, "#87562e"))
        if lvl:
            parts.append(r(x + 5, y + 9, 2, 2, "#5a3519"))
            crops.append(f'<g class="k g{col}"><g transform="translate({x},{y})">{crop(lvl)}</g></g>')
    parts.extend(crops)
    # flowers in the bottom grass
    bottom = FIELD_Y + 7 * PITCH + 6
    for _ in range(W // 22):
        fx, fy = rnd.randrange(4, W - 4), bottom + 4 + rnd.randrange(30)
        color = rnd.choice(["#ffffff", "#ffd85e", "#ff8fab", "#b892ff"])
        parts.append(r(fx, fy, 2, 2, color) + r(fx, fy + 2, 2, 2, "#4f9a3c"))
    # farmer
    body = pixels(FARMER, FARMER_PAL, 2)
    legs_a = pixels(LEGS_A, FARMER_PAL, 2)
    legs_b = pixels(LEGS_B, FARMER_PAL, 2)
    can = r(16, 13, 7, 6, "#8d99ae") + r(23, 12, 4, 2, "#8d99ae") + r(17, 11, 5, 2, "#6c7a89")
    drops = "".join(
        f'<g class="drop" style="animation-delay:{d}s">{r(26, 15, 2, 2, "#5bc0f8")}</g>'
        for d in (0, -0.17, -0.34)
    )
    parts.append(
        f'<g class="farmer">{body}<g transform="translate(0,18)"><g class="la">{legs_a}</g>'
        f'<g class="lb">{legs_b}</g></g>{can}{drops}</g>'
    )
    # sparkles in the sky
    for sx2, sy2, d in [(40, 14, 0), (W // 2, 8, -0.6), (W - 140, 20, -1.0)]:
        parts.append(f'<g class="spark" style="animation-delay:{d}s">'
                     f'{r(sx2, sy2 - 2, 1, 5, "#ffffff")}{r(sx2 - 2, sy2, 5, 1, "#ffffff")}</g>')
    # caption
    harvest = sum(1 for _, _, lvl in cells if lvl)
    text = f"{total} contributions since {since} · {harvest} crops grown in the last year"
    ty = H - 14
    font = "font-family=\"'Courier New',Courier,monospace\" font-size=\"13\" font-weight=\"700\""
    parts.append(f'<text x="{W / 2 + 1}" y="{ty + 1}" text-anchor="middle" {font} fill="#3e5c2b">{text}</text>')
    parts.append(f'<text x="{W / 2}" y="{ty}" text-anchor="middle" {font} fill="#fff8dc">{text}</text>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'shape-rendering="crispEdges" role="img" aria-labelledby="t">'
        f'<title id="t">{USER} contribution farm</title>'
        f'<style>{"".join(css)}</style>{"".join(parts)}</svg>'
    )


def main():
    if not USER:
        sys.exit("usage: python3 farm.py <github-user> [output.svg]")
    cells, total, since = load()
    svg = build_svg(cells, total, since)
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"wrote {OUT} ({len(svg) // 1024} KB, {len(cells)} days, {total} contributions since {since})")


if __name__ == "__main__":
    main()
