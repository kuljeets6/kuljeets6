#!/usr/bin/env python3
"""Render an isometric (3D) commit calendar as SVG, starting at the first commit.

Usage: GH_TOKEN=... python3 iso_commits.py <username> <out-dir>
Writes iso-commits-light.svg and iso-commits-dark.svg. Standard library only.
"""
import json, math, os, sys, urllib.request
from datetime import date, datetime, timedelta, timezone

USER, OUT = sys.argv[1], sys.argv[2]
TOKEN = os.environ["GH_TOKEN"]
MAX_WEEKS = 52          # never wider than one year
TZ = timezone(timedelta(hours=8))  # Asia/Kuala_Lumpur


def gql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        data = json.load(r)
    if "errors" in data:
        raise SystemExit(data["errors"])
    return data["data"]


YEAR_Q = """query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
  contributionsCollection(from:$from,to:$to){
    contributionCalendar{ weeks{ contributionDays{ date contributionCount } } }
    issueContributions(first:100){ nodes{ occurredAt } }
    pullRequestContributions(first:100){ nodes{ occurredAt } }
    pullRequestReviewContributions(first:100){ nodes{ occurredAt } }
    repositoryContributions(first:100){ nodes{ occurredAt } }
  } } }"""

created = datetime.fromisoformat(
    gql('query($l:String!){user(login:$l){createdAt}}', l=USER)["user"]["createdAt"].replace("Z", "+00:00"))
now = datetime.now(timezone.utc)

counts = {}
start = created
while start < now:  # GitHub allows at most one year per query
    end = min(start + timedelta(days=365), now)
    cc = gql(YEAR_Q, login=USER, **{"from": start.isoformat(), "to": end.isoformat()})["user"]["contributionsCollection"]
    for wk in cc["contributionCalendar"]["weeks"]:
        for d in wk["contributionDays"]:
            counts[d["date"]] = counts.get(d["date"], 0) + d["contributionCount"]
    # Commits only: remove issues, PRs, reviews and repo creations from each day
    for key in ("issueContributions", "pullRequestContributions",
                "pullRequestReviewContributions", "repositoryContributions"):
        for n in cc[key]["nodes"]:
            day = datetime.fromisoformat(n["occurredAt"].replace("Z", "+00:00")).astimezone(TZ).date().isoformat()
            if day in counts:
                counts[day] = max(0, counts[day] - 1)
    start = end

today = now.astimezone(TZ).date()
active = sorted(d for d, c in counts.items() if c > 0)
if not active:
    raise SystemExit("no commits yet")
# Start of the current run of activity: skip stray days separated by a 6+ month gap
first = date.fromisoformat(active[0])
for prev, nxt in zip(active, active[1:]):
    if (date.fromisoformat(nxt) - date.fromisoformat(prev)).days > 180:
        first = date.fromisoformat(nxt)

# Grid: Sunday-aligned weeks from the first commit (capped to the last MAX_WEEKS)
grid_start = first - timedelta(days=(first.weekday() + 1) % 7)
cap = today - timedelta(days=(today.weekday() + 1) % 7) - timedelta(weeks=MAX_WEEKS - 1)
grid_start = max(grid_start, cap)
days = []
d = grid_start
while d <= today:
    days.append((d, counts.get(d.isoformat(), 0)))
    d += timedelta(days=1)
weeks = (len(days) + 6) // 7

# ---- stats (over the shown range) ----
shown = [(d, c) for d, c in days if d >= first]
total = sum(c for _, c in shown)
busiest = max(shown, key=lambda x: x[1])
best = (0, None, None); run = 0; run_start = None
for d, c in shown:
    if c > 0:
        run_start = d if run == 0 else run_start
        run += 1
        if run > best[0]:
            best = (run, run_start, d)
    else:
        run = 0
cur = 0; cur_end = today if counts.get(today.isoformat(), 0) else today - timedelta(days=1)
d = cur_end
while counts.get(d.isoformat(), 0) > 0:
    cur += 1; d -= timedelta(days=1)
cur_start = d + timedelta(days=1)


def fmt(d):
    return f"{d.strftime('%b')} {d.day}"


def fmt_y(d):
    return f"{d.strftime('%b')} {d.day}, {d.year}"


# ---- geometry ----
W, H = 900, 520
MAX_BAR = 110
cell = max(9.0, min(22.0, 620 / (weeks + 7)))        # bigger cells when history is short
cx, cy = cell * math.cos(math.pi / 6), cell * math.sin(math.pi / 6)
u, v = (cx, cy), (-cx, cy)                             # week axis ↘, day axis ↙
peak = max(c for _, c in days) or 1
nz = sorted(c for _, c in days if c > 0)
quart = [nz[int(len(nz) * q)] for q in (.25, .5, .75)] if nz else [1, 1, 1]  # GitHub-style levels


def P(w, dd, lift=0.0):
    return (w * u[0] + dd * v[0], w * u[1] + dd * v[1] - lift)


# bounding box to centre the strip
xs = [P(w, dd)[0] for w in (0, weeks) for dd in (0, 7)]
ys = [P(w, dd)[1] for w in (0, weeks) for dd in (0, 7)]
ox = (W - (max(xs) - min(xs))) / 2 - min(xs)
oy = (H - (max(ys) - min(ys))) / 2 - min(ys) + MAX_BAR / 2


def shade(hex_, f):
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(x * f))) for x in (r, g, b))


def render(theme):
    dark = theme == "dark"
    bg, border = ("#0d1117", "#30363d") if dark else ("#fbfaf6", "#e8e4d9")
    text, muted, accent = ("#e6edf3", "#9198a1", "#e6edf3") if dark else ("#171614", "#5d5a54", "#171614")
    empty = "#21262d" if dark else "#ece8dd"
    levels = ["#c3cdf3", "#8c9fe6", "#5069d3", "#1f3fbf"] if not dark else ["#22306b", "#3349a0", "#4865d0", "#5f82ff"]

    def colour(c):
        if c == 0:
            return empty
        return levels[sum(c > t for t in quart)]

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">',
           f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="10" fill="{bg}" stroke="{border}"/>']

    gap = 0.12
    cells = []
    for i, (d, c) in enumerate(days):
        cells.append((i // 7, i % 7, d, c))
    cells.sort(key=lambda t: (t[0] + t[1], t[0]))      # painter's order: back to front
    for w, dd, d, c in cells:
        if d < first:
            continue
        h = 0 if c == 0 else 3 + (c / peak) ** 0.75 * MAX_BAR
        a, b = w + gap, dd + gap
        e = 1 - 2 * gap
        p0, p1, p2, p3 = (P(a, b), P(a + e, b), P(a + e, b + e), P(a, b + e))
        t0, t1, t2, t3 = (P(a, b, h), P(a + e, b, h), P(a + e, b + e, h), P(a, b + e, h))
        col = colour(c)

        def poly(pts, fill):
            s = " ".join(f"{x+ox:.1f},{y+oy:.1f}" for x, y in pts)
            out.append(f'<polygon points="{s}" fill="{fill}"/>')
        if h:
            poly([p3, p2, t2, t3], shade(col, .85))      # left face
            poly([p1, p2, t2, t1], shade(col, .70))      # right face
        tip = f"{c} commit{'s' if c != 1 else ''} on {fmt_y(d)}"
        out.append(f'<g><title>{tip}</title>')
        poly([t0, t1, t2, t3], col)
        out.append('</g>')

    def stat(x, y, label, big, unit, sub, anchor):
        out.append(f'<text x="{x}" y="{y}" fill="{muted}" font-size="15" text-anchor="{anchor}">{label}</text>')
        if anchor == "end":
            out.append(f'<text x="{x-150}" y="{y+44}" fill="{accent}" font-size="46" font-weight="500" text-anchor="end">{big}</text>')
            out.append(f'<text x="{x-140}" y="{y+26}" fill="{text}" font-size="16">{unit}</text>')
            out.append(f'<text x="{x-140}" y="{y+46}" fill="{muted}" font-size="13">{sub}</text>')
        else:
            out.append(f'<text x="{x}" y="{y+44}" fill="{accent}" font-size="46" font-weight="500">{big}</text>')
            bx = x + 30 * len(str(big)) + 8
            out.append(f'<text x="{bx}" y="{y+26}" fill="{text}" font-size="16">{unit}</text>')
            out.append(f'<text x="{bx}" y="{y+46}" fill="{muted}" font-size="13">{sub}</text>')

    out.append(f'<text x="24" y="38" fill="{text}" font-size="18" font-weight="600">Commit activity</text>')
    stat(W - 24, 70, "Total commits", f"{total:,}", "commits", f"{fmt(first)} to {fmt(today)}", "end")
    stat(W - 24, 150, "Busiest day", busiest[1], "commits", fmt_y(busiest[0]), "end")
    stat(24, H - 160, "Longest streak", best[0], "days" if best[0] != 1 else "day",
         f"{fmt(best[1])} to {fmt(best[2])}" if best[1] else "—", "start")
    stat(24, H - 80, "Current streak", cur, "days" if cur != 1 else "day",
         f"{fmt(cur_start)} to {fmt(cur_end)}" if cur else "Commit today to start one", "start")
    out.append(f'<text x="{W-24}" y="{H-16}" fill="{muted}" font-size="11" text-anchor="end">'
               f'Updated {fmt_y(today)} · includes private commits</text>')
    out.append("</svg>")
    return "\n".join(out)


os.makedirs(OUT, exist_ok=True)
for theme in ("light", "dark"):
    with open(os.path.join(OUT, f"iso-commits-{theme}.svg"), "w") as f:
        f.write(render(theme))
print(f"{weeks} weeks from {first}, {total} commits, busiest {busiest[1]} on {busiest[0]}, "
      f"longest {best[0]}, current {cur}")
