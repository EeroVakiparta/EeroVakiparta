"""Draw the profile's stats images from the GitHub API.

Reads a token from GH_TOKEN and writes four SVG files into assets/:
overview-light.svg, overview-dark.svg, activity-light.svg, activity-dark.svg.
The token must be able to read private repositories, otherwise the numbers
cover public work only. Standard library only.

Run locally:   GH_TOKEN=$(gh auth token) python scripts/build_stats.py
Run weekly:    .github/workflows/stats.yml
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

API = "https://api.github.com"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

# Repositories left out of the language share, e.g. ones that are mostly
# copied-in library code. Names only, without the owner.
EXCLUDE_REPOS = set()
TOP_LANGUAGES = 6
WIDTH = 800
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"

THEMES = {
    "light": {
        "text": "#191919", "sub": "#666666", "base": "#c2c2c2", "other": "#b4b4b4",
        "series": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"],
    },
    "dark": {
        "text": "#efefef", "sub": "#9c9c9c", "base": "#474747", "other": "#6e6e6e",
        "series": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23"],
    },
}


def request(url, payload=None):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "profile-stats",
    }
    data = json.dumps(payload).encode() if payload is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers)) as res:
        return json.load(res)


def graphql(query, **variables):
    body = request(API + "/graphql", {"query": query, "variables": variables})
    if body.get("errors"):
        sys.exit("GraphQL error: " + json.dumps(body["errors"])[:500])
    return body["data"]


def fetch():
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(days=365)
    head = graphql("""{ viewer { login
        all: repositories(ownerAffiliations: OWNER) { totalCount }
        public: repositories(ownerAffiliations: OWNER, privacy: PUBLIC) { totalCount }
        contributionsCollection { contributionYears contributionCalendar { totalContributions } } } }""")["viewer"]

    years = sorted(head["contributionsCollection"]["contributionYears"])
    parts = " ".join(
        'y%d: contributionsCollection(from: "%d-01-01T00:00:00Z", to: "%d-12-31T23:59:59Z")'
        " { contributionCalendar { totalContributions } }" % (y, y, y) for y in years)
    per_year = graphql("{ viewer { %s } }" % parts)["viewer"]
    activity = [(y, per_year["y%d" % y]["contributionCalendar"]["totalContributions"]) for y in years]

    sizes, repo_count, cursor = {}, 0, None
    while True:
        page = graphql("""query($cursor: String) { viewer {
            repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, isFork: false) {
              pageInfo { hasNextPage endCursor }
              nodes { name pushedAt
                languages(first: 30, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } } } } } }""",
                       cursor=cursor)["viewer"]["repositories"]
        for repo in page["nodes"]:
            pushed = repo["pushedAt"] and dt.datetime.fromisoformat(repo["pushedAt"].replace("Z", "+00:00"))
            if not pushed or pushed < since or repo["name"] in EXCLUDE_REPOS:
                continue
            if repo["languages"]["edges"]:
                repo_count += 1
            for edge in repo["languages"]["edges"]:
                sizes[edge["node"]["name"]] = sizes.get(edge["node"]["name"], 0) + edge["size"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    login = head["login"]
    query = urllib.parse.quote("is:pr is:merged author:%s -user:%s" % (login, login))
    merged = request(API + "/search/issues?per_page=1&q=" + query)["total_count"]

    return {
        "repos": head["all"]["totalCount"],
        "public": head["public"]["totalCount"],
        "last_year": head["contributionsCollection"]["contributionCalendar"]["totalContributions"],
        "merged": merged,
        "activity": activity,
        "languages": sizes,
        "language_repos": repo_count,
        "date": now.strftime("%Y-%m-%d"),
    }


def num(n):
    """1234567 -> '1 234 567' with thin no-break spaces."""
    return format(n, ",").replace(",", "\u202f")


def text(x, y, s, fill, size=13, weight=400, anchor="start"):
    return '<text x="%s" y="%s" fill="%s" font-size="%s" font-weight="%s" text-anchor="%s">%s</text>' % (
        x, y, fill, size, weight, anchor, escape(str(s)))


def svg(height, label, body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" '
            'role="img" aria-label="%s" font-family="%s">\n%s\n</svg>\n') % (
        WIDTH, height, WIDTH, height, escape(label), FONT, "\n".join(body))


def language_shares(sizes):
    total = sum(sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda kv: -kv[1])
    shares = [(name, size / total) for name, size in ranked[:TOP_LANGUAGES]]
    rest = sum(size for _, size in ranked[TOP_LANGUAGES:]) / total
    if rest > 0.001:
        shares.append(("Other", rest))
    return shares


def overview(d, t):
    out = []
    tiles = [
        (num(d["repos"]), "repositories, %s of them public" % num(d["public"])),
        (num(d["last_year"]), "contributions in the last 12 months"),
        (num(d["merged"]), "merged pull requests in other projects"),
    ]
    for i, (value, label) in enumerate(tiles):
        x = i * 270
        out.append(text(x, 30, value, t["text"], 28, 600))
        out.append(text(x, 52, label, t["sub"], 13))

    out.append(text(0, 98, "Languages, last 12 months", t["text"], 14, 600))
    out.append(text(0, 117, "Share of code by size in the %s repositories I pushed to, private ones included."
                    % num(d["language_repos"]), t["sub"], 12))

    shares = language_shares(d["languages"])
    gap, x = 2, 0.0
    usable = WIDTH - gap * (len(shares) - 1)
    for i, (name, share) in enumerate(shares):
        colour = t["other"] if name == "Other" else t["series"][i]
        w = max(share * usable, 2)
        out.append('<rect x="%.1f" y="132" width="%.1f" height="14" rx="3" fill="%s"/>' % (x, w, colour))
        x += w + gap
        col, row = i % 4, i // 4
        lx, ly = col * 200, 176 + row * 24
        out.append('<rect x="%d" y="%d" width="10" height="10" rx="2" fill="%s"/>' % (lx, ly - 9, colour))
        out.append('<text x="%d" y="%d" font-size="13" fill="%s">%s <tspan fill="%s">%s</tspan></text>' % (
            lx + 16, ly, t["text"], escape(name), t["sub"], "%.0f %%" % (share * 100)))
    label = "Languages in the last 12 months: " + ", ".join("%s %.0f %%" % (n, s * 100) for n, s in shares)
    return svg(210, label, out)


def activity(d, t):
    out = [
        text(0, 18, "Contributions per year", t["text"], 14, 600),
        text(0, 37, "Commits, pull requests, issues and reviews, private work included.", t["sub"], 12),
        text(WIDTH, 18, "Updated " + d["date"], t["sub"], 12, anchor="end"),
    ]
    top, bottom = 78, 222
    rows = d["activity"]
    peak = max(v for _, v in rows) or 1
    slot = WIDTH / len(rows)
    bar_w = min(48, slot * 0.6)
    for i, (year, value) in enumerate(rows):
        cx = slot * i + slot / 2
        h = max((bottom - top) * value / peak, 2 if value else 0)
        x, y, r = cx - bar_w / 2, bottom - h, min(4, h)
        out.append('<path d="M%.1f %d V%.1f Q%.1f %.1f %.1f %.1f H%.1f Q%.1f %.1f %.1f %.1f V%d Z" fill="%s"/>' % (
            x, bottom, y + r, x, y, x + r, y, x + bar_w - r, x + bar_w, y, x + bar_w, y + r, bottom,
            t["series"][0]))
        out.append(text("%.1f" % cx, "%.1f" % (y - 7), num(value), t["text"], 12, anchor="middle"))
        out.append(text("%.1f" % cx, bottom + 19, year, t["sub"], 12, anchor="middle"))
    out.append('<line x1="0" x2="%d" y1="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (WIDTH, bottom, bottom, t["base"]))
    label = "Contributions per year: " + ", ".join("%d: %s" % (y, v) for y, v in rows)
    return svg(250, label, out)


if __name__ == "__main__":
    TOKEN = os.environ.get("GH_TOKEN", "")
    if not TOKEN:
        sys.exit("GH_TOKEN is not set")
    data = fetch()
    os.makedirs(OUT, exist_ok=True)
    for theme, colours in THEMES.items():
        for name, draw in (("overview", overview), ("activity", activity)):
            with open(os.path.join(OUT, "%s-%s.svg" % (name, theme)), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(draw(data, colours))
    print("languages:", ", ".join("%s %.0f%%" % (n, s * 100) for n, s in language_shares(data["languages"])))
    print("activity:", data["activity"])
    print("repos %(repos)s, public %(public)s, last year %(last_year)s, merged %(merged)s" % data)
