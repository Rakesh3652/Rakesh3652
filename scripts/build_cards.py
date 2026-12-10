"""Builds animated GitHub and LeetCode stat cards for the profile README.

Runs daily in GitHub Actions. Uses only the Python standard library.

    python scripts/build_cards.py --out dist          # live data (needs GITHUB_TOKEN)
    python scripts/build_cards.py --out dist --demo   # sample data, for previewing
"""

import argparse
import json
import os
import urllib.request
from datetime import date, timedelta
from html import escape
from pathlib import Path

GH_USER = os.environ.get("GH_USER", "Rakesh3652")
LEETCODE_USER = os.environ.get("LEETCODE_USER", "ABSxBOSS")
UA = "Mozilla/5.0 (profile-cards; +https://github.com/" + GH_USER + ")"

FONT = "'Segoe UI', Inter, system-ui, -apple-system, Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', 'Cascadia Code', Consolas, Menlo, monospace"
W = 480

STYLE = """
  .in { animation: rise .7s cubic-bezier(.2,.8,.2,1) both }
  .grow { animation: grow 1.1s cubic-bezier(.2,.8,.2,1) both; transform-box: fill-box; transform-origin: left }
  .ring { animation: ring 1.6s cubic-bezier(.2,.8,.2,1) both }
  .glow { animation: glow 3s ease-in-out infinite }
  @keyframes rise { from { opacity: 0; transform: translateY(8px) } to { opacity: 1; transform: none } }
  @keyframes grow { from { transform: scaleX(0) } to { transform: scaleX(1) } }
  @keyframes glow { 0%,100% { opacity: .35 } 50% { opacity: .9 } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important } }
"""


# ---------------- Data ----------------

def _post_json(url: str, payload: dict, headers: dict) -> dict:
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


GITHUB_QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name color } } }
      }
    }
    contributionsCollection {
      contributionCalendar { totalContributions weeks { contributionDays { contributionCount date } } }
    }
  }
}"""


def fetch_github() -> dict:
    token = os.environ["GITHUB_TOKEN"]
    data = _post_json(
        "https://api.github.com/graphql",
        {"query": GITHUB_QUERY, "variables": {"login": GH_USER}},
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": UA},
    )
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    user = data["data"]["user"]
    repos = user["repositories"]

    sizes: dict[str, list] = {}
    for repo in repos["nodes"]:
        for edge in repo["languages"]["edges"]:
            name, color = edge["node"]["name"], edge["node"]["color"] or "#94a3b8"
            sizes.setdefault(name, [0, color])[0] += edge["size"]

    calendar = user["contributionsCollection"]["contributionCalendar"]
    days = [d for week in calendar["weeks"] for d in week["contributionDays"]]
    current, longest = _streaks(days)

    return {
        "repos": repos["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos["nodes"]),
        "followers": user["followers"]["totalCount"],
        "contributions": calendar["totalContributions"],
        "current_streak": current,
        "longest_streak": longest,
        "languages": _top_languages(sizes),
    }


def _streaks(days: list[dict]) -> tuple[int, int]:
    counts = {d["date"]: d["contributionCount"] for d in days}
    longest = run = 0
    for d in sorted(counts):
        run = run + 1 if counts[d] > 0 else 0
        longest = max(longest, run)
    day = date.today()
    if counts.get(day.isoformat(), 0) == 0:  # today isn't over yet
        day -= timedelta(days=1)
    current = 0
    while counts.get(day.isoformat(), 0) > 0:
        current += 1
        day -= timedelta(days=1)
    return current, longest


def _top_languages(sizes: dict[str, list], limit: int = 5) -> list[dict]:
    total = sum(size for size, _ in sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda item: item[1][0], reverse=True)
    top = [{"name": n, "color": c, "pct": s / total * 100} for n, (s, c) in ranked[:limit]]
    rest = 100 - sum(lang["pct"] for lang in top)
    if rest >= 0.5:
        top.append({"name": "Other", "color": "#475569", "pct": rest})
    return top


LEETCODE_QUERY = """
query($u: String!) {
  allQuestionsCount { difficulty count }
  matchedUser(username: $u) {
    profile { ranking }
    submitStatsGlobal { acSubmissionNum { difficulty count } }
  }
}"""


def fetch_leetcode() -> dict:
    try:
        data = _post_json(
            "https://leetcode.com/graphql",
            {"query": LEETCODE_QUERY, "variables": {"u": LEETCODE_USER}},
            {"Content-Type": "application/json", "Referer": "https://leetcode.com", "User-Agent": UA},
        )["data"]
        totals = {row["difficulty"]: row["count"] for row in data["allQuestionsCount"]}
        solved = {row["difficulty"]: row["count"] for row in data["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]}
        ranking = data["matchedUser"]["profile"]["ranking"]
    except Exception as exc:  # LeetCode sometimes blocks CI runners; use the public mirror
        print(f"LeetCode GraphQL failed ({exc}); trying fallback")
        data = _get_json(f"https://alfa-leetcode-api.onrender.com/{LEETCODE_USER}/solved")
        solved = {
            "All": data["solvedProblem"],
            "Easy": data["easySolved"],
            "Medium": data["mediumSolved"],
            "Hard": data["hardSolved"],
        }
        totals, ranking = {}, None
    return {"solved": solved, "totals": totals, "ranking": ranking}


DEMO_GITHUB = {
    "repos": 22, "stars": 9, "followers": 3, "contributions": 846, "current_streak": 17, "longest_streak": 41,
    "languages": [
        {"name": "JavaScript", "color": "#f1e05a", "pct": 34.2},
        {"name": "Python", "color": "#3572A5", "pct": 27.9},
        {"name": "Java", "color": "#b07219", "pct": 19.4},
        {"name": "TypeScript", "color": "#3178c6", "pct": 9.1},
        {"name": "CSS", "color": "#663399", "pct": 5.6},
        {"name": "Other", "color": "#475569", "pct": 3.8},
    ],
}
DEMO_LEETCODE = {
    "solved": {"All": 312, "Easy": 141, "Medium": 148, "Hard": 23},
    "totals": {"All": 3720, "Easy": 900, "Medium": 1950, "Hard": 870},
    "ranking": 412345,
}


# ---------------- Drawing ----------------

def _frame(height: int, title: str, subtitle: str, body: str, label: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" role="img" aria-label="{escape(label)}">
<title>{escape(label)}</title>
<style>{STYLE}</style>
<defs><linearGradient id="accent" x1="0" x2="1"><stop offset="0" stop-color="#22d3ee"/><stop offset="1" stop-color="#a78bfa"/></linearGradient></defs>
<rect x=".5" y=".5" width="{W - 1}" height="{height - 1}" rx="14" fill="#0b1020" stroke="#1e293b"/>
<rect x="24" y="22" width="34" height="3" rx="1.5" fill="url(#accent)" class="grow"/>
<text x="24" y="50" font-family="{FONT}" font-size="17" font-weight="700" fill="#f1f5f9" class="in">{escape(title)}</text>
<text x="{W - 24}" y="50" text-anchor="end" font-family="{MONO}" font-size="12" fill="#64748b" class="in">{escape(subtitle)}</text>
{body}
</svg>
"""


def github_card(stats: dict) -> str:
    items = [
        ("Public repos", stats["repos"]),
        ("Total stars", stats["stars"]),
        ("Contributions (1 yr)", stats["contributions"]),
        ("Current streak", f'{stats["current_streak"]} days'),
        ("Longest streak", f'{stats["longest_streak"]} days'),
        ("Followers", stats["followers"]),
    ]
    parts = []
    for k, (label, value) in enumerate(items):
        x = 24 + (k % 2) * 224
        y = 86 + (k // 2) * 40
        delay = f"animation-delay:{0.1 + k * 0.08:.2f}s"
        parts.append(
            f'<g class="in" style="{delay}"><text x="{x}" y="{y}" font-family="{FONT}" font-size="13" fill="#94a3b8">{escape(label)}</text>'
            f'<text x="{x + 200}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="15" font-weight="700" fill="#e2e8f0">{escape(str(value))}</text></g>'
        )

    # Language bar
    bar_y, bar_w, x = 206, W - 48, 24.0
    parts.append(f'<text x="24" y="{bar_y - 12}" font-family="{FONT}" font-size="13" fill="#94a3b8" class="in">Most used languages</text>')
    parts.append(f'<rect x="24" y="{bar_y}" width="{bar_w}" height="10" rx="5" fill="#1e293b"/>')
    parts.append(f'<clipPath id="bar"><rect x="24" y="{bar_y}" width="{bar_w}" height="10" rx="5"/></clipPath><g clip-path="url(#bar)">')
    for k, lang in enumerate(stats["languages"]):
        width = bar_w * lang["pct"] / 100
        parts.append(
            f'<rect class="grow" style="animation-delay:{0.4 + k * 0.12:.2f}s" x="{x:.1f}" y="{bar_y}" width="{width:.1f}" height="10" fill="{lang["color"]}"/>'
        )
        x += width
    parts.append("</g>")
    for k, lang in enumerate(stats["languages"]):
        lx = 24 + (k % 3) * 148
        ly = bar_y + 34 + (k // 3) * 22
        parts.append(
            f'<g class="in" style="animation-delay:{0.6 + k * 0.08:.2f}s"><circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{lang["color"]}"/>'
            f'<text x="{lx + 16}" y="{ly}" font-family="{FONT}" font-size="12.5" fill="#cbd5e1">{escape(lang["name"])} '
            f'<tspan fill="#64748b">{lang["pct"]:.1f}%</tspan></text></g>'
        )
    rows = (len(stats["languages"]) + 2) // 3
    height = bar_y + 34 + rows * 22 + 6
    return _frame(height, "GitHub activity", f"@{GH_USER}", "\n".join(parts), f"GitHub stats for {GH_USER}")


def leetcode_card(stats: dict) -> str:
    solved, totals = stats["solved"], stats["totals"]
    all_solved = solved.get("All", 0)
    all_total = totals.get("All") or 0

    # Ring
    cx, cy, r = 100, 170, 62
    circumference = 2 * 3.14159265 * r
    share = all_solved / all_total if all_total else 1
    offset = circumference * (1 - min(share, 1))
    ring = f"""
<circle cx="{cx}" cy="{cy}" r="{r + 10}" fill="none" stroke="#22d3ee" stroke-opacity=".12" stroke-width="2" class="glow"/>
<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#1e293b" stroke-width="10"/>
<style>@keyframes ring {{ from {{ stroke-dashoffset: {circumference:.1f} }} to {{ stroke-dashoffset: {offset:.1f} }} }}</style>
<circle class="ring" cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="url(#accent)" stroke-width="10" stroke-linecap="round"
  stroke-dasharray="{circumference:.1f}" stroke-dashoffset="{offset:.1f}" transform="rotate(-90 {cx} {cy})"/>
<text x="{cx}" y="{cy + 6}" text-anchor="middle" font-family="{MONO}" font-size="30" font-weight="700" fill="#f1f5f9" class="in">{all_solved}</text>
<text x="{cx}" y="{cy + 28}" text-anchor="middle" font-family="{FONT}" font-size="12" fill="#94a3b8" class="in">{"of " + str(all_total) + " solved" if all_total else "solved"}</text>
"""
    # Difficulty bars
    colors = {"Easy": "#2dd4bf", "Medium": "#fbbf24", "Hard": "#f43f5e"}
    bars, bx, bw = [], 208, W - 208 - 24
    for k, level in enumerate(["Easy", "Medium", "Hard"]):
        y = 122 + k * 48
        count, total = solved.get(level, 0), totals.get(level)
        width = bw * (count / total if total else min(count / max(all_solved, 1), 1))
        label = f"{count} / {total}" if total else str(count)
        delay = f"animation-delay:{0.3 + k * 0.15:.2f}s"
        bars.append(
            f'<g class="in" style="{delay}"><text x="{bx}" y="{y}" font-family="{FONT}" font-size="13" fill="{colors[level]}">{level}</text>'
            f'<text x="{bx + bw}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="13" fill="#e2e8f0">{label}</text></g>'
            f'<rect x="{bx}" y="{y + 9}" width="{bw}" height="8" rx="4" fill="#1e293b"/>'
            f'<rect class="grow" style="{delay}" x="{bx}" y="{y + 9}" width="{max(width, 8):.1f}" height="8" rx="4" fill="{colors[level]}"/>'
        )
    ranking = stats.get("ranking")
    if ranking:
        bars.append(
            f'<text x="{bx}" y="270" font-family="{FONT}" font-size="12" fill="#64748b" class="in" style="animation-delay:.8s">'
            f'Global ranking <tspan font-family="{MONO}" fill="#a78bfa">#{ranking:,}</tspan></text>'
        )
    return _frame(290, "LeetCode", f"@{LEETCODE_USER}", ring + "\n".join(bars), f"LeetCode stats for {LEETCODE_USER}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="dist")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    github = DEMO_GITHUB if args.demo else fetch_github()
    (out / "github-stats.svg").write_text(github_card(github), encoding="utf-8")
    print("github-stats.svg written:", {k: v for k, v in github.items() if k != "languages"})

    try:
        leetcode = DEMO_LEETCODE if args.demo else fetch_leetcode()
        (out / "leetcode-stats.svg").write_text(leetcode_card(leetcode), encoding="utf-8")
        print("leetcode-stats.svg written:", leetcode["solved"])
    except Exception as exc:  # keep the rest of the profile working
        print(f"LeetCode card skipped: {exc}")


if __name__ == "__main__":
    main()
