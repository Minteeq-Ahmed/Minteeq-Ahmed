#!/usr/bin/env python3
"""
Regenerate synced GitHub profile SVGs (stats, streak, activity graph) and
refresh the < SIGNAL.LOG > section in README.md using GitHub's GraphQL & REST APIs.

Uses only the Python 3 standard library so GitHub Actions needs no extra dependencies.
Set GH_TOKEN (a PAT with `read:user` + `repo` scope to include private contributions,
or fallback to GITHUB_TOKEN) and optionally GH_USERNAME (default: Minteeq-Ahmed).
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
README = ROOT / "README.md"

USERNAME = os.environ.get("GH_USERNAME", "Minteeq-Ahmed")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")


def api_request(url: str, payload: dict | None = None) -> dict | list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "minteeq-profile-diagnostics",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_graphql_stats(username: str, today: date) -> dict:
    # Build per-year fragments from 2025 through current year
    year_blocks = []
    for yr in range(2025, today.year + 1):
        start = f"{yr}-01-01T00:00:00Z"
        end = f"{yr}-12-31T23:59:59Z"
        year_blocks.append(
            f'''y{yr}: contributionsCollection(from: "{start}", to: "{end}") {{
      contributionCalendar {{
        totalContributions
        weeks {{ contributionDays {{ date contributionCount }} }}
      }}
    }}'''
        )

    query = f"""
    query($login: String!) {{
      user(login: $login) {{
        createdAt
        name
        pullRequests {{ totalCount }}
        issues {{ totalCount }}
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {{
          nodes {{ stargazerCount }}
        }}
        repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {{
          totalCount
        }}
        lastYear: contributionsCollection {{
          totalCommitContributions
          restrictedContributionsCount
          contributionCalendar {{
            totalContributions
            weeks {{ contributionDays {{ date contributionCount }} }}
          }}
        }}
        {" ".join(year_blocks)}
      }}
    }}
    """
    resp = api_request(
        "https://api.github.com/graphql",
        {"query": query, "variables": {"login": username}},
    )
    if "errors" in resp:
        raise RuntimeError(f"GraphQL error: {resp['errors']}")
    return resp["data"]["user"]


def fetch_signal_log(username: str, limit: int = 5) -> list[dict]:
    """Fetch recent public repository activity (latest commit or release per repo)."""
    repos = api_request(
        f"https://api.github.com/users/{username}/repos?sort=pushed&per_page=15&type=owner"
    )
    entries = []
    for repo in repos:
        name = repo["name"]
        if repo.get("private") or name.lower() == username.lower():
            continue
        html_url = repo["html_url"]
        pushed_at = repo.get("pushed_at", "")[:10]

        # Try latest commit on default branch for a crisp summary
        msg = repo.get("description") or "Updated repository"
        commit_url = html_url
        try:
            commits = api_request(
                f"https://api.github.com/repos/{username}/{name}/commits?per_page=1"
            )
            if isinstance(commits, list) and commits:
                raw_msg = commits[0]["commit"]["message"].splitlines()[0].strip()
                if raw_msg:
                    msg = raw_msg
                commit_url = commits[0].get("html_url", html_url)
                c_date = commits[0]["commit"]["author"].get("date", "")[:10]
                if c_date:
                    pushed_at = c_date
        except Exception:
            pass

        if len(msg) > 78:
            msg = msg[:75].rstrip() + "..."
        msg = msg.replace("|", "\\|")
        entries.append(
            {
                "repo": name,
                "repo_url": html_url,
                "summary": msg,
                "commit_url": commit_url,
                "date": pushed_at,
            }
        )
        if len(entries) >= limit:
            break
    return entries


def fmt_date(d_obj: date, show_year: bool = True) -> str:
    return f"{d_obj.strftime('%b')} {d_obj.day}, {d_obj.year}" if show_year else f"{d_obj.strftime('%b')} {d_obj.day}"


def compute_rank(commits: int, prs: int, issues: int, stars: int) -> tuple[str, float]:
    score = commits * 0.5 + prs * 15 + issues * 5 + stars * 20
    if score >= 1200:
        return "A+", 35.0
    if score >= 700:
        return "A", 55.0
    if score >= 350:
        return "A-", 80.0
    return "B+", 110.0


def write_stats_svg(stars: int, commits_last_year: int, prs: int, issues: int, contrib_to: int) -> None:
    rank, dashoffset = compute_rank(commits_last_year, prs, issues, stars)
    svg = f'''<svg width="467" height="195" viewBox="0 0 467 195" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="descId">
  <title id="titleId">Minteeq Ahmed's GitHub Stats, Rank: {rank}</title>
  <desc id="descId">Total Stars Earned: {stars}, Total Commits (last year): {commits_last_year:,}, Total PRs: {prs}, Total Issues: {issues}, Contributed to (last year): {contrib_to}</desc>
  <style>
    .header {{
      font: 600 18px 'Segoe UI', Ubuntu, Sans-Serif;
      fill: #38bdf8;
    }}
    .stat {{
      font: 600 14px 'Segoe UI', Ubuntu, "Helvetica Neue", Sans-Serif;
      fill: #cbd5e1;
    }}
    .bold {{
      font-weight: 700;
    }}
    .rank-text {{
      font: 800 24px 'Segoe UI', Ubuntu, Sans-Serif;
      fill: #cbd5e1;
    }}
    .icon {{
      fill: #06b6d4;
      display: block;
    }}
    .rank-circle-rim {{
      stroke: #38bdf8;
      fill: none;
      stroke-width: 6;
      opacity: 0.2;
    }}
    .rank-circle {{
      stroke: #38bdf8;
      stroke-dasharray: 251.32741228718345;
      stroke-dashoffset: {dashoffset};
      fill: none;
      stroke-width: 6;
      stroke-linecap: round;
      transform-origin: -10px 8px;
      transform: rotate(-90deg);
    }}
  </style>

  <rect x="0.5" y="0.5" rx="4.5" height="99%" width="466" fill="#081018" stroke="none"/>

  <g transform="translate(25, 35)">
    <text x="0" y="0" class="header">Minteeq Ahmed's GitHub Stats</text>
  </g>

  <g transform="translate(0, 55)">
    <g transform="translate(380, 47.5)">
      <circle class="rank-circle-rim" cx="-10" cy="8" r="40"/>
      <circle class="rank-circle" cx="-10" cy="8" r="40"/>
      <g class="rank-text">
        <text x="-10" y="8" alignment-baseline="central" dominant-baseline="central" text-anchor="middle">{rank}</text>
      </g>
    </g>

    <svg x="0" y="0">
      <g transform="translate(25, 0)">
        <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
          <path fill-rule="evenodd" d="M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25zm0 2.445L6.615 5.5a.75.75 0 01-.564.41l-3.097.45 2.24 2.184a.75.75 0 01.216.664l-.528 3.084 2.769-1.456a.75.75 0 01.698 0l2.77 1.456-.53-3.084a.75.75 0 01.216-.664l2.24-2.183-3.096-.45a.75.75 0 01-.564-.41L8 2.694v.001z"/>
        </svg>
        <text class="stat bold" x="25" y="12.5">Total Stars Earned:</text>
        <text class="stat bold" x="219.01" y="12.5">{stars}</text>
      </g>

      <g transform="translate(25, 25)">
        <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
          <path fill-rule="evenodd" d="M1.643 3.143L.427 1.927A.25.25 0 000 2.104V5.75c0 .138.112.25.25.25h3.646a.25.25 0 00.177-.427L2.715 4.215a6.5 6.5 0 11-1.18 4.458.75.75 0 10-1.493.154 8.001 8.001 0 101.6-5.684zM7.75 4a.75.75 0 01.75.75v2.992l2.028.812a.75.75 0 01-.557 1.392l-2.5-1A.75.75 0 017 8.25v-3.5A.75.75 0 017.75 4z"/>
        </svg>
        <text class="stat bold" x="25" y="12.5">Total Commits (last year):</text>
        <text class="stat bold" x="219.01" y="12.5">{commits_last_year:,}</text>
      </g>

      <g transform="translate(25, 50)">
        <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
          <path fill-rule="evenodd" d="M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z"/>
        </svg>
        <text class="stat bold" x="25" y="12.5">Total PRs:</text>
        <text class="stat bold" x="219.01" y="12.5">{prs}</text>
      </g>

      <g transform="translate(25, 75)">
        <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
          <path fill-rule="evenodd" d="M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM0 8a8 8 0 1116 0A8 8 0 010 8zm9 3a1 1 0 11-2 0 1 1 0 012 0zm-.25-6.25a.75.75 0 00-1.5 0v3.5a.75.75 0 001.5 0v-3.5z"/>
        </svg>
        <text class="stat bold" x="25" y="12.5">Total Issues:</text>
        <text class="stat bold" x="219.01" y="12.5">{issues}</text>
      </g>

      <g transform="translate(25, 100)">
        <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
          <path fill-rule="evenodd" d="M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z"/>
        </svg>
        <text class="stat bold" x="25" y="12.5">Contributed to (last year):</text>
        <text class="stat bold" x="219.01" y="12.5">{contrib_to}</text>
      </g>
    </svg>
  </g>
</svg>
'''
    (ASSETS / "github-stats.svg").write_text(svg, encoding="utf-8")


def write_streak_svg(
    total_all_time: int,
    created: date,
    cur_len: int,
    cur_start: date | None,
    cur_end: date | None,
    longest_len: int,
    longest_start: date | None,
    longest_end: date | None,
    today: date,
) -> None:
    total_range = f"{fmt_date(created, True)} - Present"
    cur_range = (
        f"{fmt_date(cur_start, cur_start.year != today.year)} - {fmt_date(cur_end, False)}"
        if cur_start and cur_end
        else "No active streak"
    )
    long_range = (
        f"{fmt_date(longest_start, True)} - {fmt_date(longest_end, longest_end.year != longest_start.year)}"
        if longest_start and longest_end
        else "—"
    )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" fill="none" role="img" aria-labelledby="streakDesc">
  <title id="streakTitle">Minteeq Ahmed's GitHub Streak</title>
  <desc id="streakDesc">Total Contributions: {total_all_time:,}, Current Streak: {cur_len} days ({cur_range}), Longest Streak: {longest_len} days ({long_range})</desc>
  <defs>
    <mask id="mask_out_ring_behind_fire">
      <rect width="495" height="195" fill="white"/>
      <ellipse cx="247.5" cy="32" rx="13" ry="18" fill="black"/>
    </mask>
  </defs>
  <rect x="0.5" y="0.5" rx="4.5" width="494" height="194" fill="#081018" stroke="none"/>

  <line x1="165" y1="28" x2="165" y2="170" stroke="#16364d" stroke-width="1"/>
  <line x1="330" y1="28" x2="330" y2="170" stroke="#16364d" stroke-width="1"/>

  <g transform="translate(82.5, 48)">
    <text x="0" y="32" text-anchor="middle" fill="#ffffff" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="700" font-size="28px">{total_all_time:,}</text>
  </g>
  <g transform="translate(82.5, 84)">
    <text x="0" y="32" text-anchor="middle" fill="#38bdf8" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="400" font-size="14px">Total Contributions</text>
  </g>
  <g transform="translate(82.5, 114)">
    <text x="0" y="32" text-anchor="middle" fill="#94a3b8" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="400" font-size="12px">{total_range}</text>
  </g>

  <g mask="url(#mask_out_ring_behind_fire)">
    <circle cx="247.5" cy="71" r="40" fill="none" stroke="#38bdf8" stroke-width="5"/>
  </g>
  <g transform="translate(247.5, 19.5)">
    <path d="M -12 -0.5 L 15 -0.5 L 15 23.5 L -12 23.5 Z" fill="none"/>
    <path d="M 1.5 0.67 C 1.5 0.67 2.24 3.32 2.24 5.47 C 2.24 7.53 0.89 9.2 -1.17 9.2 C -3.23 9.2 -4.79 7.53 -4.79 5.47 L -4.76 5.11 C -6.78 7.51 -8 10.62 -8 13.99 C -8 18.41 -4.42 22 0 22 C 4.42 22 8 18.41 8 13.99 C 8 8.6 5.41 3.79 1.5 0.67 Z M -0.29 19 C -2.07 19 -3.51 17.6 -3.51 15.86 C -3.51 14.24 -2.46 13.1 -0.7 12.74 C 1.07 12.38 2.9 11.53 3.92 10.16 C 4.31 11.45 4.51 12.81 4.51 14.2 C 4.51 16.85 2.36 19 -0.29 19 Z" fill="#06b6d4"/>
  </g>
  <g transform="translate(247.5, 48)">
    <text x="0" y="32" text-anchor="middle" fill="#ffffff" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="700" font-size="28px">{cur_len}</text>
  </g>
  <g transform="translate(247.5, 108)">
    <text x="0" y="32" text-anchor="middle" fill="#38bdf8" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="700" font-size="14px">Current Streak</text>
  </g>
  <g transform="translate(247.5, 145)">
    <text x="0" y="21" text-anchor="middle" fill="#94a3b8" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="400" font-size="12px">{cur_range}</text>
  </g>

  <g transform="translate(412.5, 48)">
    <text x="0" y="32" text-anchor="middle" fill="#ffffff" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="700" font-size="28px">{longest_len}</text>
  </g>
  <g transform="translate(412.5, 84)">
    <text x="0" y="32" text-anchor="middle" fill="#38bdf8" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="400" font-size="14px">Longest Streak</text>
  </g>
  <g transform="translate(412.5, 114)">
    <text x="0" y="32" text-anchor="middle" fill="#94a3b8" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="400" font-size="12px">{long_range}</text>
  </g>
</svg>
'''
    (ASSETS / "github-streak.svg").write_text(svg, encoding="utf-8")


def write_activity_svg(last_31: list[tuple[date, int]]) -> None:
    W, H = 960, 320
    pad_l, pad_r, pad_t, pad_b = 78, 30, 52, 56
    plot_w = W - pad_l - pad_r
    plot_h = H - pad_t - pad_b
    baseline_y = pad_t + plot_h

    counts = [c for _, c in last_31]
    max_val = max(counts) if counts else 1
    y_step = 5 if max_val <= 25 else 10
    y_max = max(5, ((max_val + y_step - 1) // y_step) * y_step)

    n = len(last_31)
    pts = []
    for i, (d_obj, c) in enumerate(last_31):
        x = pad_l + (plot_w * i) / (n - 1)
        y = pad_t + plot_h - (plot_h * c) / y_max
        pts.append((x, y, d_obj.day, c))

    d_parts = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else pts[i + 1]
        cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
        cp1y = min(baseline_y, max(pad_t, p1[1] + (p2[1] - p0[1]) / 6.0))
        cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
        cp2y = min(baseline_y, max(pad_t, p2[1] - (p3[1] - p1[1]) / 6.0))
        d_parts.append(f"C {cp1x:.2f} {cp1y:.2f}, {cp2x:.2f} {cp2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}")

    line_d = " ".join(d_parts)
    area_d = f"{line_d} L {pts[-1][0]:.2f} {baseline_y:.2f} L {pts[0][0]:.2f} {baseline_y:.2f} Z"

    grid_lines = []
    for val in range(0, y_max + 1, y_step):
        y = pad_t + plot_h - (plot_h * val) / y_max
        grid_lines.append(
            f'  <line x1="{pad_l}" y1="{y:.2f}" x2="{W - pad_r}" y2="{y:.2f}" stroke="#1e293b" stroke-width="1" stroke-dasharray="3,3"/>'
        )
        grid_lines.append(
            f'  <text x="{pad_l - 12}" y="{y + 4:.2f}" text-anchor="end" fill="#cbd5e1" font-family="\'Segoe UI\', Ubuntu, Sans-Serif" font-size="11">{val}</text>'
        )

    for x, y, day_num, _ in pts:
        grid_lines.append(
            f'  <line x1="{x:.2f}" y1="{pad_t}" x2="{x:.2f}" y2="{baseline_y}" stroke="#1e293b" stroke-width="1" stroke-dasharray="3,3"/>'
        )
        grid_lines.append(
            f'  <text x="{x:.2f}" y="{baseline_y + 18}" text-anchor="middle" fill="#cbd5e1" font-family="\'Segoe UI\', Ubuntu, Sans-Serif" font-size="11">{day_num}</text>'
        )

    dots = [
        f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="#67e8f9" stroke="#081018" stroke-width="1.2"><title>{c} contributions</title></circle>'
        for x, y, _, c in pts
    ]

    span = f"{fmt_date(last_31[0][0], True)} - {fmt_date(last_31[-1][0], True)}"
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="actDesc">
  <title id="actTitle">Contribution Activity</title>
  <desc id="actDesc">Daily GitHub contributions for Minteeq Ahmed over the last 31 days ({span})</desc>
  <defs>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0891b2" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#0891b2" stop-opacity="0.04"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" rx="6" width="{W - 1}" height="{H - 1}" fill="#081018" stroke="none"/>
  <text x="{W / 2:.1f}" y="28" text-anchor="middle" fill="#cbd5e1" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-weight="600" font-size="16">Contribution Activity</text>
  <text x="24" y="{pad_t + plot_h / 2:.1f}" text-anchor="middle" fill="#cbd5e1" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-size="12" transform="rotate(-90 24 {pad_t + plot_h / 2:.1f})">Contributions</text>
  <text x="{pad_l + plot_w / 2:.1f}" y="{H - 14}" text-anchor="middle" fill="#cbd5e1" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-size="12">Days</text>

{chr(10).join(grid_lines)}

  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" fill="none" stroke="#38bdf8" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>

{chr(10).join(dots)}
</svg>
'''
    (ASSETS / "activity-graph.svg").write_text(svg, encoding="utf-8")


def update_signal_log_in_readme(entries: list[dict]) -> None:
    if not README.exists():
        return
    content = README.read_text(encoding="utf-8")
    start_marker = "<!-- SIGNAL_LOG:START -->"
    end_marker = "<!-- SIGNAL_LOG:END -->"
    if start_marker not in content or end_marker not in content:
        return

    lines = [
        "| Date | System | Latest Signal |",
        "| :--- | :--- | :--- |",
    ]
    for e in entries:
        lines.append(
            f"| `{e['date']}` | [**{e['repo']}**]({e['repo_url']}) | [{e['summary']}]({e['commit_url']}) |"
        )
    block = f"{start_marker}\n" + "\n".join(lines) + f"\n{end_marker}"
    updated = re.sub(
        rf"{re.escape(start_marker)}.*?{re.escape(end_marker)}",
        block,
        content,
        flags=re.DOTALL,
    )
    README.write_text(updated, encoding="utf-8")


def main() -> int:
    if not TOKEN:
        print("Error: GH_TOKEN or GITHUB_TOKEN must be set.", file=sys.stderr)
        return 1

    update_svgs = os.environ.get("UPDATE_DIAGNOSTICS_SVGS", "true").lower() != "false"

    if update_svgs:
        today = datetime.now(timezone.utc).date()
        user = fetch_graphql_stats(USERNAME, today)

        days_map: dict[str, int] = {}
        for key, val in user.items():
            if key == "lastYear" or key.startswith("y"):
                for w in val["contributionCalendar"]["weeks"]:
                    for d in w["contributionDays"]:
                        dt = d["date"]
                        days_map[dt] = max(days_map.get(dt, 0), d["contributionCount"])

        created = date.fromisoformat(user["createdAt"][:10])
        sorted_dates = sorted(d for d in days_map if created <= date.fromisoformat(d) <= today)
        total_all_time = sum(days_map[d] for d in sorted_dates)

        longest_len = 0
        longest_start = longest_end = None
        cur_len = 0
        cur_start = cur_end = None

        for d_str in sorted_dates:
            d_obj = date.fromisoformat(d_str)
            if days_map[d_str] > 0:
                if cur_len == 0:
                    cur_start = d_obj
                cur_len += 1
                cur_end = d_obj
                if cur_len > longest_len:
                    longest_len = cur_len
                    longest_start = cur_start
                    longest_end = cur_end
            else:
                if d_obj == today and cur_len > 0:
                    continue
                cur_len = 0
                cur_start = cur_end = None

        last_31 = [
            (today - timedelta(days=i), days_map.get((today - timedelta(days=i)).isoformat(), 0))
            for i in range(30, -1, -1)
        ]

        stars = sum(n["stargazerCount"] for n in user["repositories"]["nodes"])
        commits_last_year = (
            user["lastYear"]["totalCommitContributions"]
            + user["lastYear"]["restrictedContributionsCount"]
        )
        prs = user["pullRequests"]["totalCount"]
        issues = user["issues"]["totalCount"]
        contrib_to = user["repositoriesContributedTo"]["totalCount"]

        ASSETS.mkdir(parents=True, exist_ok=True)
        write_stats_svg(stars, commits_last_year, prs, issues, contrib_to)
        write_streak_svg(
            total_all_time,
            created,
            cur_len,
            cur_start,
            cur_end,
            longest_len,
            longest_start,
            longest_end,
            today,
        )
        write_activity_svg(last_31)
        print(
            f"Updated diagnostics for {USERNAME}: {total_all_time} total, "
            f"{cur_len}d streak, {commits_last_year} commits/yr."
        )
    else:
        print("GH_STATS_TOKEN not set; preserving private-synced diagnostic SVGs.")

    entries = fetch_signal_log(USERNAME, limit=5)
    update_signal_log_in_readme(entries)
    print(f"Updated Signal Log with {len(entries)} entries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
