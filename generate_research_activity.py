#!/usr/bin/env python3
"""Render Protik's GitHub contribution calendar as a themed animated SVG dashboard.

The chart uses GitHub's public contribution calendar through the GraphQL API.
It does not fabricate research metrics or infer publication outcomes.
"""
from __future__ import annotations

import html
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

LOGIN = os.environ.get("PROFILE_LOGIN", "pkhunter47")
API_URL = "https://api.github.com/graphql"
QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    createdAt
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""
WIDTH, HEIGHT = 1200, 318
CELL, GAP = 12, 4
STEP = CELL + GAP
GRID_X, GRID_Y = 34, 116
GRID_W = 53 * STEP - GAP
GRAPH_X, GRAPH_Y, GRAPH_W, GRAPH_H = 925, 122, 235, 105


def get_calendar() -> dict:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is missing.")
    now = datetime.now(timezone.utc)
    end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    start = (end - timedelta(days=364)).replace(hour=0, minute=0, second=0)
    variables = {
        "login": LOGIN,
        "from": start.isoformat().replace("+00:00", "Z"),
        "to": end.isoformat().replace("+00:00", "Z"),
    }
    body = json.dumps({"query": QUERY, "variables": variables}).encode("utf-8")
    request = Request(
        API_URL,
        data=body,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "pkhunter47-research-activity",
        },
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError("GitHub GraphQL error: " + json.dumps(payload["errors"]))
    user = payload.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"Could not read public GitHub profile for {LOGIN}.")
    calendar = user["contributionsCollection"]["contributionCalendar"]
    if not calendar.get("weeks"):
        raise RuntimeError("GitHub returned an empty contribution calendar.")
    return calendar, user["createdAt"]



def get_all_time_calendar(created_at: str) -> dict:
    """Fetch public contribution history in API-safe windows and merge unique dates."""
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is missing.")
    start = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    end = datetime.now(timezone.utc).replace(hour=23, minute=59, second=59, microsecond=0)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    counts_by_date = {}
    cursor = start
    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=364), end)
        variables = {
            "login": LOGIN,
            "from": cursor.isoformat().replace("+00:00", "Z"),
            "to": chunk_end.isoformat().replace("+00:00", "Z"),
        }
        body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
        request = Request(
            API_URL,
            data=body,
            headers={
                "Authorization": f"bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "pkhunter47-research-activity",
            },
            method="POST",
        )
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("errors"):
            raise RuntimeError("GitHub GraphQL error: " + json.dumps(payload["errors"]))
        user = payload.get("data", {}).get("user")
        if not user:
            raise RuntimeError(f"Could not read public GitHub profile for {LOGIN}.")
        calendar = user["contributionsCollection"]["contributionCalendar"]
        for week in calendar.get("weeks", []):
            for day in week["contributionDays"]:
                date_text = day["date"]
                day_date = datetime.strptime(date_text, "%Y-%m-%d").date()
                if start.date() <= day_date <= end.date():
                    # Adjacent windows can include the same boundary week; keep one value.
                    counts_by_date[day_date] = max(
                        counts_by_date.get(day_date, 0),
                        int(day["contributionCount"]),
                    )
        cursor = chunk_end + timedelta(seconds=1)
    if not counts_by_date:
        raise RuntimeError("GitHub returned an empty all-time contribution calendar.")
    all_days = []
    day_date = start.date()
    while day_date <= end.date():
        all_days.append({
            "date": day_date.isoformat(),
            "contributionCount": counts_by_date.get(day_date, 0),
        })
        day_date += timedelta(days=1)
    weeks = [
        {"contributionDays": all_days[index:index + 7]}
        for index in range(0, len(all_days), 7)
    ]
    total = sum(day["contributionCount"] for day in all_days)
    return {"totalContributions": total, "weeks": weeks}


def current_streak(days: list[dict]) -> int:
    """Count consecutive contribution days, allowing today to still be in progress."""
    if not days:
        return 0
    end = len(days) - 1
    if days[end]["count"] == 0:
        end -= 1
    if end < 0 or days[end]["count"] == 0:
        return 0
    streak = 0
    for item in reversed(days[:end + 1]):
        if item["count"] <= 0:
            break
        streak += 1
    return streak


def contributions(calendar: dict) -> tuple[list[dict], list[int]]:
    days = []
    weeks = []
    for week in calendar["weeks"]:
        values = []
        for day in week["contributionDays"]:
            item = {
                "date": datetime.strptime(day["date"], "%Y-%m-%d").date(),
                "count": int(day["contributionCount"]),
            }
            days.append(item)
            values.append(item["count"])
        weeks.append(sum(values))
    days.sort(key=lambda item: item["date"])
    return days, weeks


def longest_streak(days: list[dict]) -> int:
    best = current = 0
    previous = None
    for item in days:
        if item["count"] > 0:
            if previous is not None and item["date"] == previous + timedelta(days=1):
                current += 1
            else:
                current = 1
            best = max(best, current)
            previous = item["date"]
        else:
            current = 0
            previous = None
    return best


def level(count: int) -> int:
    if count <= 0:
        return 0
    if count <= 2:
        return 1
    if count <= 5:
        return 2
    if count <= 9:
        return 3
    return 4


def render(calendar: dict, theme: str) -> str:
    days, weeks = contributions(calendar)
    total = int(calendar["totalContributions"])
    active = sum(1 for day in days if day["count"] > 0)
    streak = longest_streak(days)
    dark = theme == "dark"
    palette = (
        ["#111c2b", "#17443f", "#17796a", "#25b89d", "#75f0d0"]
        if dark
        else ["#e8edf2", "#c7eee3", "#77d2b8", "#2aa98d", "#08765f"]
    )
    bg = "#091523" if dark else "#ffffff"
    border = "#1d3447" if dark else "#d8e1e8"
    title = "#edf7ff" if dark else "#152535"
    body = "#9bb0c1" if dark else "#596d7d"
    muted = "#71899a" if dark else "#758897"
    chart_line = "#55e2cd" if dark else "#058b78"
    chart_fill = "#36d6c0" if dark else "#16a58f"
    grid_line = "#183040" if dark else "#e6edf1"
    text_ink = "#effaff" if dark else "#17283a"

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title desc">',
        '<title id="title">GitHub contribution calendar for Protik Biswas</title>',
        '<desc id="desc">Automatically refreshed heatmap and weekly trend based on the public GitHub contribution calendar.</desc>',
        '<defs>',
        '<linearGradient id="wash" x1="0" y1="0" x2="1" y2="1">',
        f'<stop offset="0" stop-color="{chart_line}" stop-opacity=".18"/>',
        f'<stop offset="1" stop-color="{chart_line}" stop-opacity="0"/>',
        '</linearGradient>',
        '<filter id="softGlow" x="-100%" y="-100%" width="300%" height="300%">',
        '<feGaussianBlur stdDeviation="3" result="blur"/>',
        '<feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>',
        '</filter>',
        '<clipPath id="heatmapClip"><rect x="{GRID_X}" y="{GRID_Y}" width="{GRID_W}" height="{7 * STEP - GAP}" rx="4"/></clipPath>',
        '<linearGradient id="heatmapSweep" x1="0" y1="0" x2="1" y2="0">',
        '<stop offset="0" stop-color="#55e2cd" stop-opacity="0"/>',
        '<stop offset=".5" stop-color="#55e2cd" stop-opacity=".24"/>',
        '<stop offset="1" stop-color="#55e2cd" stop-opacity="0"/>',
        '</linearGradient>',
        '</defs>',
        f'<rect width="{WIDTH}" height="{HEIGHT}" rx="22" fill="{bg}" stroke="{border}"/>',
        f'<path d="M22 86H1178" stroke="{border}"/>',
        f'<text x="34" y="37" fill="{chart_line}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="700" letter-spacing="2.5">PUBLIC GITHUB CONTRIBUTIONS · LAST 12 MONTHS</text>',
        f'<text x="34" y="61" fill="{body}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12">Python-generated · refreshed daily from GitHub public API</text>',
    ]

    metrics = [
        ("CONTRIBUTIONS", f"{total:,}"),
        ("ACTIVE DAYS", f"{active:,}"),
        ("LONGEST STREAK", f"{streak} days"),
    ]
    for i, (label, value) in enumerate(metrics):
        x = 735 + i * 148
        svg.extend([
            f'<text x="{x}" y="30" fill="{muted}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="8" font-weight="700" letter-spacing="1.2">{label}</text>',
            f'<text x="{x}" y="57" fill="{text_ink}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="18" font-weight="750">{html.escape(value)}</text>',
        ])

    month_seen = set()
    for index, item in enumerate(days):
        x = GRID_X + (index // 7) * STEP
        y = GRID_Y + (index % 7) * STEP
        day = item["date"]
        if day.day <= 7 and (day.year, day.month) not in month_seen:
            month_seen.add((day.year, day.month))
            month_label = day.strftime("%b").upper()
            svg.append(
                f'<text x="{x}" y="104" fill="{muted}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="8" letter-spacing=".6">{month_label}</text>'
            )
        fill = palette[level(item["count"])]
        label = f'{item["count"]} contribution{"s" if item["count"] != 1 else ""} on {day.strftime("%b")} {day.day}, {day.year}'
        if item["count"] > 0:
            pulse_delay = (index % 17) * 0.19
            dim_opacity = "0.58" if item["count"] <= 2 else "0.72"
            svg.append(
                f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="3" fill="{fill}"><title>{html.escape(label)}</title><animate attributeName="opacity" values="1;{dim_opacity};1" dur="3.2s" begin="{pulse_delay:.2f}s" repeatCount="indefinite"/></rect>'
            )
        else:
            svg.append(
                f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="3" fill="{fill}"><title>{html.escape(label)}</title></rect>'
            )

    # A soft teal scan travels across the heatmap only; labels and metrics remain still.
    svg.append(
        f'<g clip-path="url(#heatmapClip)"><rect x="{GRID_X - 170}" y="{GRID_Y}" width="170" height="{7 * STEP - GAP}" fill="url(#heatmapSweep)" opacity=".8"><animate attributeName="x" from="{GRID_X - 170}" to="{GRID_X + GRID_W}" dur="8s" repeatCount="indefinite"/></rect></g>'
    )

    max_week = max(weeks) if weeks else 0
    points = []
    for index, count in enumerate(weeks):
        x = GRAPH_X + index * (GRAPH_W / max(1, len(weeks) - 1))
        y = GRAPH_Y + GRAPH_H - (count / max(1, max_week)) * (GRAPH_H - 8)
        points.append((x, y))
    path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in points)
    area = path + f" L {GRAPH_X + GRAPH_W:.1f} {GRAPH_Y + GRAPH_H:.1f} L {GRAPH_X:.1f} {GRAPH_Y + GRAPH_H:.1f} Z"
    svg.extend([
        f'<text x="{GRAPH_X}" y="99" fill="{body}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9" font-weight="700" letter-spacing="1.5">WEEKLY PACE</text>',
        f'<path d="M{GRAPH_X} {GRAPH_Y + GRAPH_H}H{GRAPH_X + GRAPH_W}" stroke="{grid_line}" stroke-width="1"/>',
        f'<path d="{area}" fill="url(#wash)"/>',
        f'<path d="{path}" fill="none" stroke="{chart_line}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
        f'<circle r="4" fill="{chart_line}" filter="url(#softGlow)"><animateMotion dur="7s" repeatCount="indefinite" path="{path}"/></circle>',
        f'<text x="{GRAPH_X}" y="246" fill="{muted}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">weekly contributions · peak {max_week}</text>',
    ])

    legend_y = 270
    svg.append(f'<text x="34" y="{legend_y + 9}" fill="{body}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">Less</text>')
    for index, color in enumerate(palette):
        svg.append(f'<rect x="{68 + index * 17}" y="{legend_y}" width="12" height="12" rx="3" fill="{color}"/>')
    svg.append(f'<text x="160" y="{legend_y + 9}" fill="{body}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">More</text>')
    svg.append(f'<text x="925" y="278" fill="{muted}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">Public-only view; private-repository activity may not appear.</text>')
    svg.append('</svg>')
    return "\n".join(svg)



def render_stats(calendar: dict, created_at: str, theme: str) -> str:
    """Render all-time public contributions and streaks as a compact profile card."""
    days, _ = contributions(calendar)
    total = int(calendar["totalContributions"])
    active_streak = current_streak(days)
    best_streak = longest_streak(days)
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    since = created.strftime("%b %d, %Y")
    dark = theme == "dark"
    bg = "#091523" if dark else "#ffffff"
    panel = "#101e2d" if dark else "#f1f7fa"
    border = "#1d3447" if dark else "#d8e1e8"
    title = "#edf7ff" if dark else "#152535"
    muted = "#9bb0c1" if dark else "#596d7d"
    accents = (
        ["#55e2cd", "#77d7f4", "#71efc9"]
        if dark
        else ["#08765f", "#0b8ea6", "#238ab5"]
    )
    metrics = [
        (200, f"{total:,}", "PUBLIC CONTRIBUTIONS", f"Since {since}"),
        (600, f"{active_streak}", "CURRENT STREAK", "consecutive days"),
        (1000, f"{best_streak}", "LONGEST STREAK", "consecutive days"),
    ]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="220" viewBox="0 0 1200 220" role="img" aria-labelledby="title desc">',
        '<title id="title">GitHub contribution and streak statistics for Protik Biswas</title>',
        '<desc id="desc">All-time public GitHub contributions, current consecutive-day streak, and longest consecutive-day streak.</desc>',
        f'<rect x="1" y="1" width="1198" height="218" rx="22" fill="{bg}" stroke="{border}"><animate attributeName="stroke-opacity" values=".55;1;.55" dur="5s" repeatCount="indefinite"/></rect>',
        f'<text x="34" y="34" fill="{title}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12" font-weight="700" letter-spacing="2">GITHUB STATS · PUBLIC CONTRIBUTIONS</text>',
        f'<text x="1166" y="34" text-anchor="end" fill="{muted}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">Updated daily</text>',
        f'<path d="M24 52H1176" stroke="{border}"/>',
        f'<rect x="24" y="66" width="360" height="130" rx="16" fill="{panel}"/>',
        f'<rect x="420" y="66" width="360" height="130" rx="16" fill="{panel}"/>',
        f'<rect x="816" y="66" width="360" height="130" rx="16" fill="{panel}"/>',
        f'<path d="M402 78V184M798 78V184" stroke="{border}"/>',
        f'<circle cx="600" cy="101" r="31" fill="none" stroke="{accents[1]}" stroke-width="2.5" stroke-opacity=".45"><animate attributeName="r" values="29;33;29" dur="3s" repeatCount="indefinite"/><animate attributeName="stroke-opacity" values=".25;.9;.25" dur="3s" repeatCount="indefinite"/></circle>',
        f'<g transform="translate(600 101)"><circle cx="31" cy="0" r="3" fill="{accents[1]}"><animateTransform attributeName="transform" type="rotate" from="0 0 0" to="360 0 0" dur="6s" repeatCount="indefinite"/></circle></g>',
    ]
    for (x, value, label, note), accent in zip(metrics, accents):
        svg.extend([
            f'<text x="{x}" y="111" text-anchor="middle" fill="{accent}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="38" font-weight="800">{html.escape(value)}</text>',
            f'<text x="{x}" y="145" text-anchor="middle" fill="{title}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="700" letter-spacing="1.2">{label}</text>',
            f'<text x="{x}" y="171" text-anchor="middle" fill="{muted}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11">{html.escape(note)}</text>',
            f'<circle cx="{x}" cy="187" r="2.5" fill="{accent}"><animate attributeName="opacity" values=".35;1;.35" dur="2.6s" repeatCount="indefinite"/></circle>',
        ])
    svg.append("</svg>")
    return chr(10).join(svg)




def main() -> int:
    calendar, created_at = get_calendar()
    all_time_calendar = get_all_time_calendar(created_at)
    for theme in ("dark", "light"):
        filename = f"research-activity-{theme}.svg"
        with open(filename, "w", encoding="utf-8", newline="\n") as output:
            output.write(render(calendar, theme))
            output.write("\n")
        stats_filename = f"research-stats-{theme}.svg"
        with open(stats_filename, "w", encoding="utf-8", newline="\n") as output:
            output.write(render_stats(all_time_calendar, created_at, theme))
            output.write("\n")
        print(f"Updated {filename} and {stats_filename}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Could not update the activity cards: {error}", file=sys.stderr)
        raise
