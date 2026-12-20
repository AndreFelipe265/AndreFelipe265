#!/usr/bin/env python3
"""Generate assets/pet.svg (Ziggy reactive cyber-cat) from real GitHub activity."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
from pathlib import Path
from typing import Any
import urllib.error
import urllib.request

DEFAULT_USER = "AndreFelipe265"
REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_SVG = REPO_ROOT / "assets" / "pet.svg"
MONO_FONT = "'JetBrains Mono', 'Hack', 'Fira Code', 'Noto Sans Mono', ui-monospace, monospace"

BOT_LOGINS = {"github-actions[bot]", "github-actions", "dependabot[bot]"}
AUTO_COMMIT_PREFIXES = ("chore(pet):", "chore(rpg):", "chore(battleship):")


def github_get(url: str, token: str | None) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{DEFAULT_USER}-ziggy-pet",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_iso(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def compute_streak(active_dates: set[dt.date], today: dt.date) -> int:
    if not active_dates:
        return 0
    cursor = today if today in active_dates else (today - dt.timedelta(days=1))
    if cursor not in active_dates:
        return 1
    streak = 0
    while cursor in active_dates:
        streak += 1
        cursor -= dt.timedelta(days=1)
    return streak


def detect_github_mood(user: str, token: str | None) -> tuple[str, str]:
    """Return (mood, status_detail) based on real public GitHub activity."""
    now = dt.datetime.now(dt.timezone.utc)
    cutoff_3d = now - dt.timedelta(days=3)
    cutoff_7d = now - dt.timedelta(days=7)

    events: list[dict[str, Any]] = github_get(
        f"https://api.github.com/users/{user}/events/public?per_page=100", token
    )
    repos: list[dict[str, Any]] = github_get(
        f"https://api.github.com/users/{user}/repos?sort=pushed&per_page=6&type=owner",
        token,
    )

    # 1. PARTY: any release published in the last 7 days
    for ev in events:
        if ev.get("type") == "ReleaseEvent":
            created = parse_iso(ev.get("created_at"))
            payload = ev.get("payload") or {}
            if created and created >= cutoff_7d and payload.get("action") == "published":
                release = payload.get("release") or {}
                tag = release.get("tag_name") or "new release"
                repo_short = (ev.get("repo") or {}).get("name", "").split("/")[-1]
                label = f"{repo_short} {tag}".strip()
                return "party", f"New release shipped recently ({label})!"

    # 2. ALERT: latest completed workflow run (within last 7d) on recent repos failed
    for repo in repos[:5]:
        if repo.get("fork"):
            continue
        repo_name = repo.get("name")
        if not repo_name:
            continue
        try:
            runs_data = github_get(
                f"https://api.github.com/repos/{user}/{repo_name}/actions/runs?per_page=3",
                token,
            )
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            continue
        completed = [
            r for r in (runs_data.get("workflow_runs") or []) if r.get("status") == "completed"
        ]
        if not completed:
            continue
        latest = completed[0]
        updated = parse_iso(latest.get("updated_at") or latest.get("created_at"))
        if updated and updated >= cutoff_7d and latest.get("conclusion") == "failure":
            wf_name = latest.get("name") or "CI"
            return "alert", f"Workflow '{wf_name}' failed in {repo_name} — checking logs..."

    # 3. HAPPY vs SLEEP: real human commits/pushes in the last 3 days
    recent_commits = 0
    active_dates: set[dt.date] = set()
    latest_push_dt: dt.datetime | None = None

    for ev in events:
        if ev.get("type") != "PushEvent":
            continue
        actor_login = ((ev.get("actor") or {}).get("login") or "").lower()
        if actor_login in BOT_LOGINS:
            continue
        created = parse_iso(ev.get("created_at"))
        if not created:
            continue

        payload = ev.get("payload") or {}
        commits = payload.get("commits") or []
        human_commits = [
            c
            for c in commits
            if not str(c.get("message") or "").strip().lower().startswith(AUTO_COMMIT_PREFIXES)
        ]
        # Note: GitHub Events API may omit commit array while setting size/head
        commit_count = len(human_commits) if commits else int(payload.get("size") or 1)
        if commits and not human_commits:
            continue

        active_dates.add(created.date())
        if latest_push_dt is None or created > latest_push_dt:
            latest_push_dt = created
        if created >= cutoff_3d:
            recent_commits += max(1, commit_count)

    # Fallback check on non-profile repo pushed_at timestamps
    for repo in repos:
        if repo.get("fork") or repo.get("name") == user:
            continue
        pushed = parse_iso(repo.get("pushed_at"))
        if pushed:
            active_dates.add(pushed.date())
            if latest_push_dt is None or pushed > latest_push_dt:
                latest_push_dt = pushed
            if pushed >= cutoff_3d and recent_commits == 0:
                recent_commits = 1

    if recent_commits > 0 or (latest_push_dt and latest_push_dt >= cutoff_3d):
        streak = max(1, compute_streak(active_dates, now.date()))
        day_word = "day" if streak == 1 else "days"
        commit_word = "commit" if recent_commits == 1 else "commits"
        count_part = f" · {recent_commits} {commit_word} (last 3d)" if recent_commits > 0 else ""
        return "happy", f"{streak}-{day_word} streak{count_part}"

    if latest_push_dt:
        idle_days = max(4, (now - latest_push_dt).days)
        return "sleep", f"{idle_days} days without public commits · recharging mana"

    return "sleep", "4+ days without public commits · recharging mana"


def build_ziggy_svg(mood: str, detail: str) -> str:
    presets: dict[str, dict[str, str]] = {
        "happy": {
            "badge": "● active (coding)",
            "badge_color": "#50fa7b",
            "default_detail": "Active commit streak · systems nominal",
            "energy": "████████░░ 86%",
            "mood_text": "purring & compiling",
            "quote": '"Compiling kernels & chasing laser pointers at 3 AM."',
        },
        "party": {
            "badge": "★ release-party",
            "badge_color": "#bd93f9",
            "default_detail": "New release shipped in the last 7 days!",
            "energy": "██████████ 100%",
            "mood_text": "shipping to prod",
            "quote": '"Shipped cleanly on Friday and nothing exploded!"',
        },
        "alert": {
            "badge": "✗ ci-alert (failed)",
            "badge_color": "#ff5555",
            "default_detail": "Public workflow failed · investigating logs...",
            "energy": "██████░░░░ 62%",
            "mood_text": "tail puffed, reading logs",
            "quote": '"Wait... who pushed to main without running tests?!"',
        },
        "sleep": {
            "badge": "○ idle (hibernating)",
            "badge_color": "#8be9fd",
            "default_detail": "4+ days without public commits · recharging mana",
            "energy": "████░░░░░░ 42%",
            "mood_text": "curled up on a warm server",
            "quote": '"zzZ... dreaming of zero-downtime migrations... zzZ"',
        },
    }

    cfg = presets.get(mood, presets["happy"])
    raw_detail = detail or cfg["default_detail"]
    if len(raw_detail) > 64:
        raw_detail = raw_detail[:61] + "..."
    safe_detail = html.escape(raw_detail)
    safe_energy = html.escape(cfg["energy"])
    safe_mood_text = html.escape(cfg["mood_text"])
    safe_quote = html.escape(cfg["quote"])
    safe_badge = html.escape(cfg["badge"])

    if mood == "happy":
        eyes_svg = """
      <rect x="76" y="78" width="8" height="8" fill="#50fa7b">
        <animate attributeName="height" values="8;8;1;8" keyTimes="0;0.9;0.95;1" dur="3.6s" repeatCount="indefinite"/>
      </rect>
      <rect x="104" y="78" width="8" height="8" fill="#50fa7b">
        <animate attributeName="height" values="8;8;1;8" keyTimes="0;0.9;0.95;1" dur="3.6s" repeatCount="indefinite"/>
      </rect>"""
        extra_svg = f"""
    <!-- Mini CachyOS laptop + floating code glyph -->
    <rect x="116" y="102" width="36" height="22" rx="2" fill="#313244" stroke="#00aa88" stroke-width="1.5"/>
    <circle cx="134" cy="113" r="4" fill="#59c8b2">
      <animate attributeName="opacity" values="0.45;1;0.45" dur="1.5s" repeatCount="indefinite"/>
    </circle>
    <rect x="110" y="124" width="46" height="4" rx="1" fill="#45475a"/>
    <text x="145" y="64" fill="#50fa7b" font-family="{MONO_FONT}" font-size="12" font-weight="bold">&lt;/&gt;
      <animate attributeName="y" values="68;52;68" dur="2.4s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0.3;1;0.3" dur="2.4s" repeatCount="indefinite"/>
    </text>"""
    elif mood == "party":
        eyes_svg = """
      <path d="M75 84 L80 78 L85 84" stroke="#f1fa8c" stroke-width="3" fill="none" stroke-linecap="square"/>
      <path d="M103 84 L108 78 L113 84" stroke="#f1fa8c" stroke-width="3" fill="none" stroke-linecap="square"/>"""
        extra_svg = """
    <!-- Party hat + falling confetti -->
    <polygon points="94,38 82,60 106,60" fill="#bd93f9"/>
    <circle cx="94" cy="36" r="4" fill="#50fa7b"/>
    <circle cx="50" cy="54" r="2.5" fill="#ff79c6"><animate attributeName="cy" values="46;122" dur="2.1s" repeatCount="indefinite"/></circle>
    <circle cx="146" cy="60" r="2.5" fill="#50fa7b"><animate attributeName="cy" values="46;124" dur="1.8s" repeatCount="indefinite"/></circle>
    <circle cx="130" cy="48" r="2.5" fill="#f1fa8c"><animate attributeName="cy" values="44;118" dur="2.5s" repeatCount="indefinite"/></circle>"""
    elif mood == "alert":
        eyes_svg = """
      <rect x="74" y="76" width="11" height="11" fill="#f1fa8c"/>
      <rect x="78" y="79" width="4" height="5" fill="#11111b"/>
      <rect x="103" y="76" width="11" height="11" fill="#f1fa8c"/>
      <rect x="107" y="79" width="4" height="5" fill="#11111b"/>"""
        extra_svg = f"""
    <!-- Pulsing incident alert badge -->
    <g>
      <rect x="132" y="48" width="24" height="24" rx="4" fill="#ff5555"/>
      <text x="144" y="65" text-anchor="middle" fill="#ffffff" font-family="{MONO_FONT}" font-size="15" font-weight="bold">!</text>
      <animate attributeName="opacity" values="1;0.25;1" dur="0.9s" repeatCount="indefinite"/>
    </g>"""
    else:
        eyes_svg = """
      <rect x="75" y="82" width="10" height="3" fill="#8be9fd"/>
      <rect x="103" y="82" width="10" height="3" fill="#8be9fd"/>"""
        extra_svg = f"""
    <!-- Floating Zzz -->
    <text x="130" y="72" fill="#bd93f9" font-family="{MONO_FONT}" font-size="13" font-weight="bold">z
      <animate attributeName="y" values="76;56" dur="2.8s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0;1;0" dur="2.8s" repeatCount="indefinite"/>
    </text>
    <text x="144" y="58" fill="#8be9fd" font-family="{MONO_FONT}" font-size="15" font-weight="bold">Z
      <animate attributeName="y" values="66;44" dur="2.8s" begin="0.9s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0;1;0" dur="2.8s" begin="0.9s" repeatCount="indefinite"/>
    </text>"""

    return f"""<svg width="800" height="158" viewBox="0 0 800 158" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <radialGradient id="ziggyPurpleGlow" cx="92%" cy="92%" r="60%">
      <stop offset="0%" stop-color="#bd93f9" stop-opacity="0.22"/>
      <stop offset="45%" stop-color="#6b21a8" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#1e1e2e" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="ziggyCachyGlow" cx="16%" cy="38%" r="38%">
      <stop offset="0%" stop-color="#00aa88" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#1e1e2e" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- Window frame & radial glows identical to terminal.svg -->
  <rect x="2" y="2" width="796" height="154" rx="8" fill="#1e1e2e"/>
  <rect x="2" y="2" width="796" height="154" rx="8" fill="url(#ziggyPurpleGlow)"/>
  <rect x="2" y="2" width="796" height="154" rx="8" fill="url(#ziggyCachyGlow)"/>
  <rect x="2" y="2" width="796" height="154" rx="8" fill="none" stroke="#45475a" stroke-width="1.5"/>

  <!-- KDE Plasma titlebar identical to terminal.svg -->
  <path d="M2 10C2 5.58172 5.58172 2 10 2H790C794.418 2 798 5.58172 798 10V36H2V10Z" fill="#181825"/>
  <line x1="2" y1="36" x2="798" y2="36" stroke="#bd93f9" stroke-width="1.2" opacity="0.6"/>
  <text x="400" y="23" text-anchor="middle" fill="#bd93f9" font-family="{MONO_FONT}" font-size="12">andrefelipe@linux: ~/pet</text>

  <!-- KDE Breeze window buttons (Minimize, Maximize, Close) -->
  <path d="M717 16.5L722 21.5L727 16.5" stroke="#cdd6f4" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M743 21.5L748 16.5L753 21.5" stroke="#cdd6f4" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="774" cy="19" r="9" fill="#313244" opacity="0.8"/>
  <path d="M770 15L778 23M778 15L770 23" stroke="#f8f8f2" stroke-width="1.6" stroke-linecap="round"/>

  <!-- Pixel-art sprite viewport & Ziggy Cyber-Cat -->
  <g transform="translate(0, 5)">
    <rect x="22" y="42" width="146" height="96" rx="6" fill="#181825" stroke="#313244"/>
    <g>
      <animateTransform attributeName="transform" type="translate" values="0 0; 0 -2; 0 0" dur="2.2s" repeatCount="indefinite"/>
      <rect x="48" y="98" width="8" height="18" fill="#bd93f9"/>
      <rect x="42" y="90" width="8" height="12" fill="#bd93f9"/>
      <polygon points="68,52 68,68 82,64" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <polygon points="120,52 120,68 106,64" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <rect x="66" y="64" width="56" height="38" rx="6" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
      <rect x="62" y="100" width="64" height="26" rx="6" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
      <rect x="91" y="87" width="6" height="4" rx="1" fill="#ff79c6"/>
      <line x1="56" y1="84" x2="66" y2="85" stroke="#6272a4" stroke-width="2"/>
      <line x1="56" y1="90" x2="66" y2="89" stroke="#6272a4" stroke-width="2"/>
      <line x1="122" y1="85" x2="132" y2="84" stroke="#6272a4" stroke-width="2"/>
      <line x1="122" y1="89" x2="132" y2="90" stroke="#6272a4" stroke-width="2"/>{eyes_svg}
    </g>{extra_svg}
  </g>

  <!-- Terminal prompt & telemetry in exact terminal.svg colors -->
  <text x="190" y="63" font-family="{MONO_FONT}" font-size="13">
    <tspan fill="#50fa7b" font-weight="bold">andrefelipe</tspan><tspan fill="#6272a4">@</tspan><tspan fill="#bd93f9" font-weight="bold">linux</tspan><tspan fill="#6272a4">:~$ </tspan><tspan fill="#f8f8f2" font-weight="bold">systemctl status ziggy</tspan>
  </text>
  <text x="772" y="63" text-anchor="end" fill="{cfg["badge_color"]}" font-family="{MONO_FONT}" font-size="12" font-weight="bold">{safe_badge}</text>

  <text x="190" y="89" font-family="{MONO_FONT}" font-size="12.5">
    <tspan fill="#8be9fd" font-weight="bold">Status: </tspan><tspan fill="#f8f8f2">{safe_detail}</tspan>
  </text>
  <text x="190" y="112" font-family="{MONO_FONT}" font-size="12.5">
    <tspan fill="#50fa7b" font-weight="bold">Energy: </tspan><tspan fill="#f8f8f2">{safe_energy}</tspan><tspan fill="#6272a4">  ·  </tspan><tspan fill="#ff79c6" font-weight="bold">Mood: </tspan><tspan fill="#f8f8f2">{safe_mood_text}</tspan>
  </text>
  <text x="190" y="135" font-family="{MONO_FONT}" font-size="12.5">
    <tspan fill="#f1fa8c" font-weight="bold">Log:    </tspan><tspan fill="#cdd6f4">{safe_quote}</tspan>
  </text>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Update Ziggy reactive pet SVG.")
    parser.add_argument(
        "--user",
        default=os.environ.get("GITHUB_REPOSITORY_OWNER") or DEFAULT_USER,
        help="GitHub username to inspect",
    )
    parser.add_argument(
        "--mood",
        choices=("auto", "happy", "party", "alert", "sleep"),
        default=os.environ.get("FORCE_MOOD") or "auto",
        help="Force a specific mood or detect automatically from GitHub API",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_SVG,
        help="Output SVG file path",
    )
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or None
    mood = args.mood
    detail = ""

    if mood == "auto":
        try:
            mood, detail = detect_github_mood(args.user, token)
            print(f"[ziggy] Detected mood='{mood}' ({detail})")
        except Exception as exc:  # noqa: BLE001
            mood = "happy"
            detail = "Active commit streak · systems nominal"
            print(f"[ziggy] API unavailable ({exc}); falling back to mood='{mood}'")
    else:
        print(f"[ziggy] Forced mood='{mood}'")

    svg_content = build_ziggy_svg(mood, detail)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg_content, encoding="utf-8")
    print(f"[ziggy] Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
