#!/usr/bin/env python3
"""
Live GitHub Analytics & Grade Generator
Fetches real-time GitHub activity for dulanachathurma via GraphQL (with REST fallback),
computes deterministic engineering grades, and regenerates:
  - assets/stats-grade-card.svg
  - assets/commit-grade-chart.svg
"""

from __future__ import annotations

import json
import math
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

GITHUB_USERNAME = os.environ.get("GITHUB_USERNAME", "dulanachathurma")
ROOT_DIR = Path(__file__).resolve().parent.parent
STATS_CARD_PATH = ROOT_DIR / "assets" / "stats-grade-card.svg"
COMMIT_CHART_PATH = ROOT_DIR / "assets" / "commit-grade-chart.svg"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    followers {
      totalCount
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        stargazerCount
        forkCount
      }
    }
    pullRequests(first: 1) {
      totalCount
    }
    mergedPRs: pullRequests(states: MERGED) {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
  }
}
"""


def http_json(url: str, token: str | None = None, payload: dict | None = None) -> dict | list | None:
    headers = {
        "User-Agent": "dulanachathurma-analytics-updater/1.0",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"[WARN] HTTP {e.code} for {url}: {e.reason}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"[WARN] Request failed for {url}: {e}", file=sys.stderr)
        return None


def fetch_graphql_metrics(token: str) -> dict | None:
    resp = http_json(
        "https://api.github.com/graphql",
        token=token,
        payload={"query": GRAPHQL_QUERY, "variables": {"login": GITHUB_USERNAME}},
    )
    if not isinstance(resp, dict) or "errors" in resp or not resp.get("data", {}).get("user"):
        if isinstance(resp, dict) and "errors" in resp:
            print(f"[WARN] GraphQL errors: {resp['errors']}", file=sys.stderr)
        return None

    user = resp["data"]["user"]
    repos = user["repositories"]
    nodes = repos.get("nodes") or []
    total_stars = sum(int(r.get("stargazerCount", 0)) for r in nodes)
    total_forks = sum(int(r.get("forkCount", 0)) for r in nodes)

    cc = user["contributionsCollection"]
    total_commits = int(cc.get("totalCommitContributions", 0)) + int(cc.get("restrictedContributionsCount", 0))
    total_prs = int(user.get("pullRequests", {}).get("totalCount", 0))
    merged_prs = int(user.get("mergedPRs", {}).get("totalCount", 0))
    total_issues = int(cc.get("totalIssueContributions", 0))
    total_contributions = int(cc.get("contributionCalendar", {}).get("totalContributions", 0))
    public_repos = int(repos.get("totalCount", 0))
    followers = int(user.get("followers", {}).get("totalCount", 0))

    weeks = cc.get("contributionCalendar", {}).get("weeks", [])
    weekly_series = []
    all_days = []
    for w in weeks:
        days = w.get("contributionDays", [])
        if not days:
            continue
        week_sum = sum(int(d.get("contributionCount", 0)) for d in days)
        week_start = days[0].get("date", "")
        weekly_series.append({"label": format_short_date(week_start), "count": week_sum})
        all_days.extend(days)

    active_30d = 0
    current_streak = 0
    if all_days:
        last_30 = all_days[-30:]
        active_30d = sum(1 for d in last_30 if int(d.get("contributionCount", 0)) > 0)
        # Count streak up to today (allow today to be 0 if day just started)
        rev = list(reversed(all_days))
        idx = 0
        if rev and int(rev[0].get("contributionCount", 0)) == 0:
            idx = 1
        while idx < len(rev) and int(rev[idx].get("contributionCount", 0)) > 0:
            current_streak += 1
            idx += 1

    return {
        "source": "graphql",
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_commits": total_commits,
        "total_contributions": total_contributions,
        "total_prs": total_prs,
        "merged_prs": merged_prs,
        "total_issues": total_issues,
        "public_repos": public_repos,
        "followers": followers,
        "active_30d": active_30d,
        "current_streak": current_streak,
        "weekly_series": weekly_series[-8:],
    }


def fetch_rest_metrics(token: str | None = None) -> dict:
    user = http_json(f"https://api.github.com/users/{GITHUB_USERNAME}", token=token) or {}
    repos = http_json(f"https://api.github.com/users/{GITHUB_USERNAME}/repos?per_page=100&type=owner", token=token) or []
    prs_all = http_json(f"https://api.github.com/search/issues?q=author:{GITHUB_USERNAME}+type:pr", token=token) or {}
    prs_merged = http_json(f"https://api.github.com/search/issues?q=author:{GITHUB_USERNAME}+type:pr+is:merged", token=token) or {}
    issues_all = http_json(f"https://api.github.com/search/issues?q=author:{GITHUB_USERNAME}+type:issue", token=token) or {}
    commits_search = http_json(f"https://api.github.com/search/commits?q=author:{GITHUB_USERNAME}", token=token) or {}
    events = http_json(f"https://api.github.com/users/{GITHUB_USERNAME}/events/public?per_page=100", token=token) or []

    owned_repos = [r for r in repos if isinstance(r, dict) and not r.get("fork")]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in owned_repos)
    total_forks = sum(int(r.get("forks_count", 0)) for r in owned_repos)
    public_repos = int(user.get("public_repos", len(owned_repos)))
    followers = int(user.get("followers", 0))

    total_prs = int(prs_all.get("total_count", 0))
    merged_prs = int(prs_merged.get("total_count", 0))
    total_issues = int(issues_all.get("total_count", 0))
    total_commits = int(commits_search.get("total_count", 0))

    # Build 8-week bucket from public PushEvents as REST fallback
    now = datetime.now(timezone.utc).date()
    buckets = []
    for i in range(7, -1, -1):
        start = now - timedelta(days=i * 7 + 6)
        end = now - timedelta(days=i * 7)
        buckets.append({"start": start, "end": end, "label": start.strftime("%b %d"), "count": 0})

    active_dates = set()
    if isinstance(events, list):
        for ev in events:
            if not isinstance(ev, dict):
                continue
            created = ev.get("created_at", "")[:10]
            if not created:
                continue
            try:
                d = datetime.strptime(created, "%Y-%m-%d").date()
            except ValueError:
                continue
            active_dates.add(d)
            count = 1
            if ev.get("type") == "PushEvent":
                count = max(1, int(ev.get("payload", {}).get("size", 1)))
            for b in buckets:
                if b["start"] <= d <= b["end"]:
                    b["count"] += count
                    break

    active_30d = sum(1 for d in active_dates if (now - d).days <= 30)
    weekly_series = [{"label": b["label"], "count": b["count"]} for b in buckets]

    return {
        "source": "rest",
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_commits": total_commits,
        "total_contributions": total_commits + total_prs + total_issues,
        "total_prs": total_prs,
        "merged_prs": merged_prs,
        "total_issues": total_issues,
        "public_repos": public_repos,
        "followers": followers,
        "active_30d": active_30d,
        "current_streak": min(active_30d, 7),
        "weekly_series": weekly_series,
    }


def format_short_date(iso_date: str) -> str:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%b %d")
    except Exception:
        return iso_date[-5:] if len(iso_date) >= 5 else iso_date


def score_to_tier(pct: float) -> str:
    if pct >= 80:
        return "A"
    if pct >= 55:
        return "B"
    return "C"


def compute_grade_and_score(m: dict) -> dict:
    commit_pts = min(35.0, (m["total_commits"] / 1500.0) * 35.0)
    pr_pts = min(25.0, (m["merged_prs"] / 40.0) * 18.0 + (m["total_prs"] / 60.0) * 7.0)
    repo_pts = min(15.0, (m["total_stars"] / 100.0) * 10.0 + (m["public_repos"] / 40.0) * 5.0)
    consistency_pts = min(15.0, (m["active_30d"] / 20.0) * 10.0 + (m["current_streak"] / 14.0) * 5.0)
    community_pts = min(10.0, (m["total_issues"] / 10.0) * 6.0 + (m["followers"] / 20.0) * 4.0)

    total_score = round(min(100.0, commit_pts + pr_pts + repo_pts + consistency_pts + community_pts), 1)

    if total_score >= 95:
        grade = "S"
    elif total_score >= 88:
        grade = "A+"
    elif total_score >= 80:
        grade = "A"
    elif total_score >= 72:
        grade = "A-"
    elif total_score >= 64:
        grade = "B+"
    elif total_score >= 55:
        grade = "B"
    elif total_score >= 45:
        grade = "C+"
    else:
        grade = "C"

    return {
        "score": total_score,
        "grade": grade,
        "commit_tier": score_to_tier((commit_pts / 35.0) * 100.0),
        "pr_tier": score_to_tier((pr_pts / 25.0) * 100.0),
        "consistency_tier": score_to_tier(((repo_pts + consistency_pts) / 30.0) * 100.0),
    }


def render_stats_grade_card(m: dict, g: dict, updated_utc: str) -> str:
    radius = 44
    circumference = 2 * math.pi * radius
    dashoffset = circumference * (1.0 - (g["score"] / 100.0))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 540 226" width="540" height="226" role="img" aria-label="{GITHUB_USERNAME} Live GitHub Stats and Engineering Grade">
  <defs>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#151515"/>
      <stop offset="100%" stop-color="#1b1b1b"/>
    </linearGradient>
    <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffb74d"/>
      <stop offset="50%" stop-color="#ff9800"/>
      <stop offset="100%" stop-color="#f57c00"/>
    </linearGradient>
    <style>
      .title {{ font-family: 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif; font-size: 17px; font-weight: 700; fill: #ff9800; }}
      .label {{ font-family: 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif; font-size: 13px; font-weight: 600; fill: #e5e7eb; }}
      .val {{ font-family: 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif; font-size: 13.5px; font-weight: 700; fill: #ffffff; }}
      .grade {{ font-family: 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif; font-size: 28px; font-weight: 800; fill: #ffffff; }}
      .sub {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 10px; fill: #9ca3af; }}
    </style>
  </defs>

  <rect x="1" y="1" width="538" height="224" rx="10" fill="url(#cardBg)" stroke="#2e2e2e" stroke-width="1.5"/>

  <!-- Header -->
  <text x="24" y="34" class="title">Dulana Chathurma's GitHub Stats</text>
  <g transform="translate(446, 18)">
    <rect x="0" y="0" width="70" height="20" rx="10" fill="#262626" stroke="#ff9800" stroke-width="0.9"/>
    <circle cx="13" cy="10" r="3.5" fill="#22c55e">
      <animate attributeName="opacity" values="1;0.3;1" dur="1.8s" repeatCount="indefinite"/>
    </circle>
    <text x="42" y="13.5" text-anchor="middle" fill="#ffb74d" font-family="monospace" font-size="10" font-weight="700">LIVE</text>
  </g>

  <!-- Stats Rows (Left Column) -->
  <g transform="translate(24, 62)">
    <!-- Row 1: Stars -->
    <g transform="translate(0, 0)">
      <path d="M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25z" fill="#ff9800" transform="translate(0, -11) scale(0.95)"/>
      <text x="24" y="0" class="label">Total Stars Earned:</text>
      <text x="242" y="0" class="val">{m["total_stars"]:,}</text>
    </g>

    <!-- Row 2: Commits -->
    <g transform="translate(0, 25)">
      <path d="M10.5 7.75a2.5 2.5 0 11-5 0 2.5 2.5 0 015 0zm1.43.75a4.002 4.002 0 01-7.86 0H.75a.75.75 0 110-1.5h3.32a4.001 4.001 0 017.86 0h3.32a.75.75 0 110 1.5h-3.32z" fill="#ff9800" transform="translate(0, -11) scale(0.95)"/>
      <text x="24" y="0" class="label">Total Commits (1Y):</text>
      <text x="242" y="0" class="val">{m["total_commits"]:,}</text>
    </g>

    <!-- Row 3: PRs -->
    <g transform="translate(0, 50)">
      <path d="M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z" fill="#ff9800" transform="translate(0, -11) scale(0.95)"/>
      <text x="24" y="0" class="label">Total PRs (Merged):</text>
      <text x="242" y="0" class="val">{m["total_prs"]:,} ({m["merged_prs"]:,})</text>
    </g>

    <!-- Row 4: Issues -->
    <g transform="translate(0, 75)">
      <path d="M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM0 8a8 8 0 1116 0A8 8 0 010 8zm9 3a1 1 0 11-2 0 1 1 0 012 0zm-.25-6.25a.75.75 0 00-1.5 0v3.5a.75.75 0 001.5 0v-3.5z" fill="#ff9800" transform="translate(0, -11) scale(0.95)"/>
      <text x="24" y="0" class="label">Total Issues:</text>
      <text x="242" y="0" class="val">{m["total_issues"]:,}</text>
    </g>

    <!-- Row 5: Repos -->
    <g transform="translate(0, 100)">
      <path d="M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9z" fill="#ff9800" transform="translate(0, -11) scale(0.95)"/>
      <text x="24" y="0" class="label">Owned Repositories:</text>
      <text x="242" y="0" class="val">{m["public_repos"]:,}</text>
    </g>

    <!-- Row 6: Active Consistency -->
    <g transform="translate(0, 125)">
      <path d="M8 0a8 8 0 110 16A8 8 0 018 0zm.5 4.75a.75.75 0 00-1.5 0v3.5a.75.75 0 00.471.696l2.5 1a.75.75 0 00.557-1.392L8.5 7.742V4.75z" fill="#ff9800" transform="translate(0, -11) scale(0.95)"/>
      <text x="24" y="0" class="label">Active Days (30d):</text>
      <text x="242" y="0" class="val">{m["active_30d"]} / 30</text>
    </g>
  </g>

  <!-- Right Column: Circular Progress Ring & Calculated Grade -->
  <g transform="translate(432, 118)">
    <circle cx="0" cy="0" r="{radius}" fill="none" stroke="#2c2c2c" stroke-width="8"/>
    <circle cx="0" cy="0" r="{radius}" fill="none" stroke="url(#ringGrad)" stroke-width="8" stroke-linecap="round"
            stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{dashoffset:.2f}" transform="rotate(-90)"/>
    <text x="0" y="6" text-anchor="middle" class="grade">{g["grade"]}</text>
    <text x="0" y="25" text-anchor="middle" fill="#ffb74d" font-family="monospace" font-size="10.5" font-weight="700">{g["score"]}/100</text>
  </g>

  <!-- Footer -->
  <text x="24" y="211" class="sub">Total Contributions (1Y): {m["total_contributions"]:,}  •  Updated {updated_utc} ({m["source"].upper()})</text>
</svg>
'''


def tier_colors(tier: str) -> tuple[str, str, str]:
    if tier == "A":
        return ("#22c55e", "#14532d", "#4ade80")
    if tier == "B":
        return ("#ff9800", "#431407", "#ffb74d")
    return ("#f59e0b", "#451a03", "#fcd34d")


def render_commit_grade_chart(m: dict, g: dict, updated_utc: str) -> str:
    series = m.get("weekly_series") or [{"label": "Recent", "count": m["total_commits"]}]
    max_val = max([1] + [int(item["count"]) for item in series])

    bars_svg = []
    chart_base_y = 182
    max_bar_h = 128
    start_x = 64
    step_x = 64

    for idx, item in enumerate(series[:8]):
        cnt = int(item["count"])
        bar_h = max(8, int((cnt / max_val) * max_bar_h)) if cnt > 0 else 6
        bar_y = chart_base_y - bar_h
        x = start_x + idx * step_x
        bars_svg.append(f'''    <g>
      <rect x="{x}" y="{bar_y}" width="38" height="{bar_h}" rx="5" fill="url(#orangeBar)">
        <animate attributeName="opacity" values="0.88;1;0.88" dur="3.2s" begin="{idx * 0.2:.1f}s" repeatCount="indefinite"/>
      </rect>
      <text x="{x + 19}" y="{bar_y - 6}" text-anchor="middle" fill="#ffb74d" class="mono" font-size="10" font-weight="700">{cnt}</text>
      <text x="{x + 19}" y="200" text-anchor="middle" fill="#9ca3af" class="mono" font-size="9.2">{item["label"]}</text>
    </g>''')

    bars_joined = "\n".join(bars_svg)

    c_stroke, c_fill, c_text = tier_colors(g["commit_tier"])
    p_stroke, p_fill, p_text = tier_colors(g["pr_tier"])
    k_stroke, k_fill, k_text = tier_colors(g["consistency_tier"])

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 320" width="100%" role="img" aria-label="{GITHUB_USERNAME} Live Weekly Commit Activity and Engineering Grade Chart">
  <defs>
    <linearGradient id="darkBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#151515"/>
      <stop offset="100%" stop-color="#1c1c1c"/>
    </linearGradient>
    <linearGradient id="orangeBar" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ffb74d"/>
      <stop offset="55%" stop-color="#ff9800"/>
      <stop offset="100%" stop-color="#e65100"/>
    </linearGradient>
    <style>
      .sans {{ font-family: 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, sans-serif; }}
      .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    </style>
  </defs>

  <rect x="1.5" y="1.5" width="997" height="317" rx="16" fill="url(#darkBg)" stroke="#2e2e2e" stroke-width="1.5"/>

  <!-- Header -->
  <text x="30" y="38" fill="#ff9800" class="sans" font-size="18" font-weight="800">
    Weekly Commit Activity &amp; Live Engineering Grade
  </text>
  <text x="30" y="57" fill="#9ca3af" class="sans" font-size="11.5">
    Real GitHub contributions for @{GITHUB_USERNAME} · {m["total_commits"]:,} commits (1Y) · Updated {updated_utc}
  </text>

  <!-- Live Pill -->
  <g transform="translate(808, 22)">
    <rect x="0" y="0" width="162" height="24" rx="12" fill="#242424" stroke="#ff9800" stroke-width="1"/>
    <circle cx="16" cy="12" r="4" fill="#22c55e">
      <animate attributeName="opacity" values="1;0.3;1" dur="1.6s" repeatCount="indefinite"/>
    </circle>
    <text x="90" y="16" text-anchor="middle" fill="#ffb74d" class="mono" font-size="10" font-weight="700">GRADE {g["grade"]} ({g["score"]})</text>
  </g>

  <!-- Left Panel: 8-Week Real Commit Bar Chart -->
  <g transform="translate(28, 76)">
    <rect x="0" y="0" width="592" height="220" rx="12" fill="#1a1a1a" stroke="#2c2c2c" stroke-width="1.2"/>
    <g stroke="#262626" stroke-width="1">
      <line x1="48" y1="38" x2="568" y2="38"/>
      <line x1="48" y1="86" x2="568" y2="86"/>
      <line x1="48" y1="134" x2="568" y2="134"/>
      <line x1="48" y1="182" x2="568" y2="182" stroke="#404040"/>
    </g>
    <text x="40" y="42" text-anchor="end" fill="#737373" class="mono" font-size="9.5">{max_val}</text>
    <text x="40" y="90" text-anchor="end" fill="#737373" class="mono" font-size="9.5">{max_val * 2 // 3}</text>
    <text x="40" y="138" text-anchor="end" fill="#737373" class="mono" font-size="9.5">{max_val // 3}</text>
    <text x="40" y="185" text-anchor="end" fill="#737373" class="mono" font-size="9.5">0</text>
{bars_joined}
  </g>

  <!-- Right Panel: Live Calculated Grade Breakdown (A, B, C) -->
  <g transform="translate(638, 76)">
    <!-- Tier 1: Commit Velocity -->
    <rect x="0" y="0" width="332" height="64" rx="12" fill="#1a1a1a" stroke="#2c2c2c" stroke-width="1.2"/>
    <rect x="14" y="14" width="36" height="36" rx="9" fill="{c_fill}" stroke="{c_stroke}" stroke-width="1.3"/>
    <text x="32" y="39" text-anchor="middle" fill="{c_text}" class="sans" font-size="19" font-weight="800">{g["commit_tier"]}</text>
    <text x="64" y="28" fill="#ffffff" class="sans" font-size="12.5" font-weight="700">Commit Velocity ({m["total_commits"]:,} / 1Y)</text>
    <text x="64" y="46" fill="#9ca3af" class="sans" font-size="10.5">{m["total_contributions"]:,} total yearly contributions</text>

    <!-- Tier 2: PR & Upstream Delivery -->
    <g transform="translate(0, 78)">
      <rect x="0" y="0" width="332" height="64" rx="12" fill="#1a1a1a" stroke="#2c2c2c" stroke-width="1.2"/>
      <rect x="14" y="14" width="36" height="36" rx="9" fill="{p_fill}" stroke="{p_stroke}" stroke-width="1.3"/>
      <text x="32" y="39" text-anchor="middle" fill="{p_text}" class="sans" font-size="19" font-weight="800">{g["pr_tier"]}</text>
      <text x="64" y="28" fill="#ffffff" class="sans" font-size="12.5" font-weight="700">Pull Request Delivery</text>
      <text x="64" y="46" fill="#9ca3af" class="sans" font-size="10.5">{m["merged_prs"]:,} merged PRs · {m["total_prs"]:,} total PRs</text>
    </g>

    <!-- Tier 3: Consistency & Reach -->
    <g transform="translate(0, 156)">
      <rect x="0" y="0" width="332" height="64" rx="12" fill="#1a1a1a" stroke="#2c2c2c" stroke-width="1.2"/>
      <rect x="14" y="14" width="36" height="36" rx="9" fill="{k_fill}" stroke="{k_stroke}" stroke-width="1.3"/>
      <text x="32" y="39" text-anchor="middle" fill="{k_text}" class="sans" font-size="19" font-weight="800">{g["consistency_tier"]}</text>
      <text x="64" y="28" fill="#ffffff" class="sans" font-size="12.5" font-weight="700">Consistency &amp; Repositories</text>
      <text x="64" y="46" fill="#9ca3af" class="sans" font-size="10.5">{m["active_30d"]}/30 active days · {m["public_repos"]} repos · {m["total_stars"]} stars</text>
    </g>
  </g>
</svg>
'''


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    print(f"Fetching live GitHub metrics for @{GITHUB_USERNAME} (token={'yes' if token else 'no'})")

    metrics = fetch_graphql_metrics(token) if token else None
    if metrics is None:
        print("[INFO] Falling back to GitHub REST API...")
        metrics = fetch_rest_metrics(token)

    grade_info = compute_grade_and_score(metrics)
    updated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    print(f"Metrics ({metrics['source']}): commits={metrics['total_commits']}, prs={metrics['total_prs']} (merged={metrics['merged_prs']}), stars={metrics['total_stars']}, repos={metrics['public_repos']}, active_30d={metrics['active_30d']}")
    print(f"Calculated Grade: {grade_info['grade']} ({grade_info['score']}/100)")

    STATS_CARD_PATH.write_text(render_stats_grade_card(metrics, grade_info, updated_utc), encoding="utf-8")
    COMMIT_CHART_PATH.write_text(render_commit_grade_chart(metrics, grade_info, updated_utc), encoding="utf-8")
    print(f"Generated {STATS_CARD_PATH.name} and {COMMIT_CHART_PATH.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
