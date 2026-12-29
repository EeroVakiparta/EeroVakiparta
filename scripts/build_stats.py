"""Draw the profile's stats images from the GitHub API.

Reads a token from GH_TOKEN and writes each chart into assets/ as
<name>-light.svg and <name>-dark.svg. The token must be able to read private
repositories, otherwise the numbers cover public work only. Standard library
only. See scripts/README.md for how to run it and how to add a chart.
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

API = "https://api.github.com"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

# Repositories left out of the language share and the commit clock, e.g. ones
# that are mostly copied-in library code. Names only, without the owner.
EXCLUDE_REPOS = {"Leukailu"}  # a copy of the Rocket framework source, not my code
# Left out of the hour-of-day chart only: repositories whose commits are made by a
# scheduled job under my name, which would show the job's clock instead of mine.
CLOCK_EXCLUDE = {"openclaw-config"}
SKIP_LANGUAGES = {"TypeScript", "JavaScript", "HTML", "CSS", "SCSS"}
TOP_LANGUAGES = 6
LOCAL_TIME = ZoneInfo("Europe/Helsinki")
WIDTH = 800
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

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


# ---------------------------------------------------------------- data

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


def fetch_calendar(years):
    """Every day of every year: {date: contribution count}."""
    days = {}
    for year in years:
        weeks = graphql("""query($from: DateTime!, $to: DateTime!) { viewer {
            contributionsCollection(from: $from, to: $to) { contributionCalendar {
              weeks { contributionDays { date contributionCount } } } } } }""",
                        **{"from": "%d-01-01T00:00:00Z" % year, "to": "%d-12-31T23:59:59Z" % year})
        for week in weeks["viewer"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                days[dt.date.fromisoformat(day["date"])] = day["contributionCount"]
    return days


def fetch_repos():
    """Own, non-fork repositories with their language sizes."""
    repos, cursor = [], None
    while True:
        page = graphql("""query($cursor: String) { viewer {
            repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, isFork: false) {
              pageInfo { hasNextPage endCursor }
              nodes { name isEmpty
                languages(first: 30, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } } } } } }""",
                       cursor=cursor)["viewer"]["repositories"]
        repos += [r for r in page["nodes"] if r["name"] not in EXCLUDE_REPOS]
        if not page["pageInfo"]["hasNextPage"]:
            return repos
        cursor = page["pageInfo"]["endCursor"]


def fetch_commit_hours(login, user_id, repos):
    """Commits I authored on the default branch of my own repositories, by local hour."""
    hours = [0] * 24
    for repo in repos:
        if repo["isEmpty"] or repo["name"] in CLOCK_EXCLUDE:
            continue
        cursor = None
        while True:
            data = graphql("""query($owner: String!, $name: String!, $id: ID!, $cursor: String) {
                repository(owner: $owner, name: $name) { defaultBranchRef { target { ... on Commit {
                  history(first: 100, after: $cursor, author: {id: $id}) {
                    pageInfo { hasNextPage endCursor } nodes { authoredDate } } } } } } }""",
                           owner=login, name=repo["name"], id=user_id, cursor=cursor)
            ref = data["repository"]["defaultBranchRef"]
            if not ref:
                break
            history = ref["target"]["history"]
            for node in history["nodes"]:
                stamp = dt.datetime.fromisoformat(node["authoredDate"].replace("Z", "+00:00"))
                hours[stamp.astimezone(LOCAL_TIME).hour] += 1
            if not history["pageInfo"]["hasNextPage"]:
                break
            cursor = history["pageInfo"]["endCursor"]
    return hours


def fetch():
    head = graphql("""{ viewer { login id
        all: repositories(ownerAffiliations: OWNER) { totalCount }
        public: repositories(ownerAffiliations: OWNER, privacy: PUBLIC) { totalCount }
        contributionsCollection { contributionYears } } }""")["viewer"]
    years = sorted(head["contributionsCollection"]["contributionYears"])
    days = fetch_calendar(years)
    repos = fetch_repos()

    sizes, language_repos = {}, 0
    for repo in repos:
        edges = [e for e in repo["languages"]["edges"] if e["node"]["name"] not in SKIP_LANGUAGES]
        language_repos += bool(edges)
        for edge in edges:
            sizes[edge["node"]["name"]] = sizes.get(edge["node"]["name"], 0) + edge["size"]

    login = head["login"]
    query = urllib.parse.quote("is:pr is:merged author:%s -user:%s" % (login, login))
    merged = request(API + "/search/issues?per_page=1&q=" + query)["total_count"]

    today = dt.datetime.now(LOCAL_TIME).date()
    by_weekday = [0] * 7
    streak = best_streak = 0
    for day in sorted(days):
        if day > today:
            break
        by_weekday[day.weekday()] += days[day]
        streak = streak + 1 if days[day] else 0
        best_streak = max(best_streak, streak)
    busiest = max(days, key=lambda day: days[day])
    this_year = sum(n for day, n in days.items() if day.year == today.year)

    return {
        "repos": head["all"]["totalCount"],
        "public": head["public"]["totalCount"],
        "total": sum(days.values()),
        "first_year": years[0],
        "merged": merged,
        "activity": [(y, sum(n for day, n in days.items() if day.year == y)) for y in years],
        "languages": sizes,
        "language_repos": language_repos,
        "by_weekday": by_weekday,
        "by_hour": fetch_commit_hours(login, head["id"], repos),
        "streak": best_streak,
        "busiest": (busiest, days[busiest]),
        "per_day": round(this_year / today.timetuple().tm_yday),
        "year": today.year,
        "date": today.isoformat(),
    }


# ---------------------------------------------------------------- drawing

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


def tiles(items, t):
    """A row of big numbers with a label under each."""
    out = []
    for i, (value, label) in enumerate(items):
        x = i * WIDTH / len(items)
        out.append(text("%.0f" % x, 30, value, t["text"], 28, 600))
        out.append(text("%.0f" % x, 52, label, t["sub"], 13))
    return out


def bar(cx, width, value, peak, top, bottom, colour):
    """One column with a rounded top, standing on the baseline. Returns (svg, y of its top)."""
    h = max((bottom - top) * value / peak, 2 if value else 0)
    x, y, r = cx - width / 2, bottom - h, min(4, h, width / 2)
    path = '<path d="M%.1f %d V%.1f Q%.1f %.1f %.1f %.1f H%.1f Q%.1f %.1f %.1f %.1f V%d Z" fill="%s"/>' % (
        x, bottom, y + r, x, y, x + r, y, x + width - r, x + width, y, x + width, y + r, bottom, colour)
    return path, y


def baseline(x1, x2, y, t):
    return '<line x1="%d" x2="%d" y1="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (x1, x2, y, y, t["base"])


def language_shares(sizes):
    total = sum(sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda kv: -kv[1])
    shares = [(name, size / total) for name, size in ranked[:TOP_LANGUAGES]]
    rest = sum(size for _, size in ranked[TOP_LANGUAGES:]) / total
    if rest > 0.001:
        shares.append(("Other", rest))
    return shares


def overview(d, t):
    out = tiles([
        (num(d["repos"]), "repositories, %s of them public" % num(d["public"])),
        (num(d["total"]), "contributions since %d" % d["first_year"]),
        (num(d["merged"]), "merged pull requests in other projects"),
    ], t)
    out.append(text(0, 98, "Programming languages, all time", t["text"], 14, 600))
    out.append(text(0, 117, "Share by code size among the languages shown, across %s of my repositories, private ones included."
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
    label = "Programming languages, all time: " + ", ".join("%s %.0f %%" % (n, s * 100) for n, s in shares)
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
    for i, (year, value) in enumerate(rows):
        cx = slot * i + slot / 2
        path, y = bar(cx, min(48, slot * 0.6), value, peak, top, bottom, t["series"][0])
        out.append(path)
        out.append(text("%.1f" % cx, "%.1f" % (y - 7), num(value), t["text"], 12, anchor="middle"))
        out.append(text("%.1f" % cx, bottom + 19, year, t["sub"], 12, anchor="middle"))
    out.append(baseline(0, WIDTH, bottom, t))
    label = "Contributions per year: " + ", ".join("%d: %s" % (y, v) for y, v in rows)
    return svg(250, label, out)


def habits(d, t):
    day, count = d["busiest"]
    out = tiles([
        ("%s days" % num(d["streak"]), "longest streak, no day off"),
        (num(count), "busiest day, %d %s %d" % (day.day, MONTHS[day.month - 1], day.year)),
        (num(d["per_day"]), "contributions a day in %d" % d["year"]),
    ], t)
    top, bottom = 150, 262

    # Left: weekday share of all contributions.
    left = 330
    out.append(text(0, 98, "By weekday", t["text"], 14, 600))
    out.append(text(0, 117, "Share of all contributions since %d." % d["first_year"], t["sub"], 12))
    total = sum(d["by_weekday"]) or 1
    peak = max(d["by_weekday"]) or 1
    slot = left / 7
    for i, value in enumerate(d["by_weekday"]):
        cx = slot * i + slot / 2
        path, y = bar(cx, 30, value, peak, top, bottom, t["series"][0])
        out.append(path)
        out.append(text("%.1f" % cx, "%.1f" % (y - 6), "%.0f %%" % (100 * value / total), t["text"], 11, anchor="middle"))
        out.append(text("%.1f" % cx, bottom + 19, WEEKDAYS[i], t["sub"], 12, anchor="middle"))
    out.append(baseline(0, left, bottom, t))

    # Right: hour of day of my own commits.
    x0 = 400
    out.append(text(x0, 98, "By hour of the day", t["text"], 14, 600))
    out.append(text(x0, 117, "%s commits in my own repositories, Finnish time." % num(sum(d["by_hour"])), t["sub"], 12))
    total = sum(d["by_hour"]) or 1
    peak = max(d["by_hour"]) or 1
    slot = (WIDTH - x0) / 24
    for hour, value in enumerate(d["by_hour"]):
        cx = x0 + slot * hour + slot / 2
        path, y = bar(cx, 12, value, peak, top, bottom, t["series"][0])
        out.append(path)
        if value == peak:
            out.append(text("%.1f" % cx, "%.1f" % (y - 6), "%.0f %%" % (100 * value / total), t["text"], 11, anchor="middle"))
        if hour % 6 == 0 or hour == 23:
            out.append(text("%.1f" % cx, bottom + 19, "%02d" % hour, t["sub"], 12, anchor="middle"))
    out.append(baseline(x0, WIDTH, bottom, t))

    best_day = WEEKDAYS[d["by_weekday"].index(max(d["by_weekday"]))]
    best_hour = d["by_hour"].index(max(d["by_hour"]))
    label = "Most active weekday %s, most active hour %02d:00. Longest streak %d days." % (best_day, best_hour, d["streak"])
    return svg(295, label, out)


# To add a chart: write a function like the three above and list it here.
CHARTS = {"overview": overview, "activity": activity, "habits": habits}

if __name__ == "__main__":
    TOKEN = os.environ.get("GH_TOKEN", "")
    if not TOKEN:
        sys.exit("GH_TOKEN is not set")
    data = fetch()
    os.makedirs(OUT, exist_ok=True)
    for theme, colours in THEMES.items():
        for name, draw in CHARTS.items():
            with open(os.path.join(OUT, "%s-%s.svg" % (name, theme)), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(draw(data, colours))
    print("languages:", ", ".join("%s %.0f%%" % (n, s * 100) for n, s in language_shares(data["languages"])))
    print("activity:", data["activity"])
    print("weekday Mon..Sun:", data["by_weekday"])
    print("hour 00..23:", data["by_hour"])
    print("repos %(repos)s, public %(public)s, total %(total)s, merged %(merged)s, streak %(streak)s, "
          "busiest %(busiest)s, per day %(per_day)s" % data)
