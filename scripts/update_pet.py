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
        sprite_svg = f"""
    <!-- Desk -->
    <rect x="30" y="126" width="130" height="4" rx="2" fill="#313244"/>
    <!-- Wagging tail -->
    <g>
      <path d="M48 118 C33 116 31 98 40 93" stroke="#bd93f9" stroke-width="5" stroke-linecap="round" fill="none"/>
      <animateTransform attributeName="transform" type="rotate" values="-5 48 118; 7 48 118; -5 48 118" dur="1.8s" repeatCount="indefinite"/>
    </g>
    <!-- Body seated in 3/4 profile facing laptop -->
    <rect x="46" y="93" width="50" height="33" rx="10" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
    <polygon points="51,48 50,62 63,59" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
    <polygon points="94,48 95,62 82,59" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
    <rect x="48" y="59" width="50" height="35" rx="7" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
    <line x1="39" y1="78" x2="48" y2="79" stroke="#6272a4" stroke-width="1.8"/>
    <line x1="39" y1="83" x2="48" y2="82" stroke="#6272a4" stroke-width="1.8"/>
    <line x1="98" y1="79" x2="105" y2="78" stroke="#6272a4" stroke-width="1.8"/>
    <line x1="98" y1="82" x2="105" y2="83" stroke="#6272a4" stroke-width="1.8"/>
    <rect x="64" y="72" width="7" height="8" fill="#50fa7b">
      <animate attributeName="height" values="8;8;1;8" keyTimes="0;0.9;0.95;1" dur="3.6s" repeatCount="indefinite"/>
    </rect>
    <rect x="84" y="72" width="7" height="8" fill="#50fa7b">
      <animate attributeName="height" values="8;8;1;8" keyTimes="0;0.9;0.95;1" dur="3.6s" repeatCount="indefinite"/>
    </rect>
    <rect x="76" y="82" width="5" height="3.5" rx="1" fill="#ff79c6"/>
    <!-- Typing paws -->
    <rect x="98" y="114" width="14" height="7" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8">
      <animate attributeName="y" values="113;119;113" dur="0.36s" repeatCount="indefinite"/>
    </rect>
    <rect x="85" y="119" width="14" height="7" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8">
      <animate attributeName="y" values="119;113;119" dur="0.36s" repeatCount="indefinite"/>
    </rect>
    <!-- CachyOS laptop -->
    <rect x="96" y="122" width="42" height="4" rx="1.5" fill="#45475a"/>
    <polygon points="130,125 138,93 156,93 148,125" fill="#242938" stroke="#00aa88" stroke-width="1.6" stroke-linejoin="round"/>
    <circle cx="143" cy="109" r="3.2" fill="#59c8b2">
      <animate attributeName="opacity" values="0.4;1;0.4" dur="1.5s" repeatCount="indefinite"/>
    </circle>
    <text x="114" y="68" fill="#50fa7b" font-family="{MONO_FONT}" font-size="12" font-weight="bold">&lt;/&gt;
      <animate attributeName="y" values="72;54;72" dur="2.3s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0.25;1;0.25" dur="2.3s" repeatCount="indefinite"/>
    </text>"""
    elif mood == "party":
        sprite_svg = """
    <!-- Jump shadow -->
    <ellipse cx="95" cy="131" rx="25" ry="2.8" fill="#11111b">
      <animate attributeName="rx" values="25;18;25" dur="0.8s" repeatCount="indefinite"/>
    </ellipse>
    <g>
      <animateTransform attributeName="transform" type="translate" values="0 2; 0 -3.5; 0 2" dur="0.8s" repeatCount="indefinite"/>
      <path d="M73 115 C54 113 53 95 61 89" stroke="#bd93f9" stroke-width="5" stroke-linecap="round" fill="none"/>
      <rect x="76" y="120" width="13" height="9" rx="4" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
      <rect x="101" y="120" width="13" height="9" rx="4" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
      <rect x="72" y="92" width="46" height="30" rx="11" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
      <rect x="83" y="98" width="24" height="18" rx="7" fill="#313244"/>
      <!-- Raised celebrating paws -->
      <g transform="rotate(-32 74 96)">
        <rect x="66" y="73" width="12" height="23" rx="6" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
        <circle cx="72" cy="78" r="2" fill="#ff79c6"/>
      </g>
      <g transform="rotate(32 116 96)">
        <rect x="112" y="73" width="12" height="23" rx="6" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
        <circle cx="118" cy="78" r="2" fill="#ff79c6"/>
      </g>
      <!-- Head + party hat -->
      <polygon points="70,52 70,65 82,62" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <polygon points="120,52 120,65 108,62" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <polygon points="95,48 86,62 104,62" fill="#bd93f9"/>
      <circle cx="95" cy="47" r="2.8" fill="#50fa7b"/>
      <rect x="68" y="62" width="54" height="32" rx="7" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
      <path d="M77 78 L82 73 L87 78" stroke="#f1fa8c" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M103 78 L108 73 L113 78" stroke="#f1fa8c" stroke-width="2.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M90 83 Q95 89 100 83 Z" fill="#ff79c6"/>
    </g>
    <!-- Falling confetti -->
    <circle cx="40" cy="54" r="2.4" fill="#ff79c6"><animate attributeName="cy" values="48;126" dur="1.9s" repeatCount="indefinite"/></circle>
    <circle cx="52" cy="60" r="2.2" fill="#8be9fd"><animate attributeName="cy" values="48;126" dur="2.4s" begin="0.7s" repeatCount="indefinite"/></circle>
    <circle cx="140" cy="58" r="2.4" fill="#50fa7b"><animate attributeName="cy" values="48;126" dur="1.7s" repeatCount="indefinite"/></circle>
    <circle cx="152" cy="50" r="2.2" fill="#f1fa8c"><animate attributeName="cy" values="48;126" dur="2.2s" begin="0.4s" repeatCount="indefinite"/></circle>"""
    elif mood == "alert":
        sprite_svg = f"""
    <!-- Startled arched back & puffed tail -->
    <g>
      <animateTransform attributeName="transform" type="translate" values="-0.7 0; 0.7 0; -0.7 0" dur="0.22s" repeatCount="indefinite"/>
      <path d="M128 104 L124 88 L128 84 L124 70 L129 66 L127 54 L135 59 L140 54 L139 67 L143 72 L138 85 L142 90 L135 104 Z" fill="#242938" stroke="#bd93f9" stroke-width="2" stroke-linejoin="round"/>
      <rect x="113" y="104" width="7" height="25" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
      <rect x="123" y="102" width="7" height="27" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
      <rect x="65" y="102" width="7" height="27" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
      <rect x="75" y="104" width="7" height="25" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
      <path d="M64 106 C66 74 128 74 131 106 C121 108 115 95 98 95 C81 95 75 108 64 106 Z" fill="#242938" stroke="#bd93f9" stroke-width="2" stroke-linejoin="round"/>
      <path d="M84 81 L89 73 L94 79 L99 71 L104 79 L109 73 L114 81" fill="#242938" stroke="#bd93f9" stroke-width="1.8" stroke-linejoin="round"/>
      <polygon points="31,63 45,67 41,77" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <polygon points="93,63 79,67 83,77" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <rect x="38" y="65" width="48" height="33" rx="7" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
      <rect x="45" y="73" width="11" height="11" rx="2" fill="#f1fa8c"/>
      <rect x="49.5" y="76.5" width="3" height="4.5" fill="#11111b"/>
      <rect x="68" y="73" width="11" height="11" rx="2" fill="#f1fa8c"/>
      <rect x="72.5" y="76.5" width="3" height="4.5" fill="#11111b"/>
      <rect x="59.5" y="85" width="5" height="3" rx="1" fill="#ff79c6"/>
      <path d="M56 91 Q59 89 62 91 T68 91" stroke="#ff5555" stroke-width="1.6" fill="none" stroke-linecap="round"/>
      <line x1="29" y1="80" x2="38" y2="82" stroke="#6272a4" stroke-width="1.8"/>
      <line x1="29" y1="87" x2="38" y2="86" stroke="#6272a4" stroke-width="1.8"/>
    </g>
    <!-- Pulsing alert badge -->
    <g>
      <rect x="99" y="47" width="20" height="20" rx="4" fill="#ff5555"/>
      <text x="109" y="62" text-anchor="middle" fill="#ffffff" font-family="{MONO_FONT}" font-size="14" font-weight="bold">!</text>
      <animate attributeName="opacity" values="1;0.25;1" dur="0.85s" repeatCount="indefinite"/>
    </g>"""
    else:
        sprite_svg = f"""
    <!-- Warm 1U mini-server -->
    <rect x="32" y="122" width="126" height="9" rx="2.5" fill="#242938" stroke="#45475a" stroke-width="1.2"/>
    <circle cx="40" cy="126.5" r="1.6" fill="#50fa7b">
      <animate attributeName="opacity" values="0.3;1;0.3" dur="2.4s" repeatCount="indefinite"/>
    </circle>
    <circle cx="46" cy="126.5" r="1.6" fill="#00aa88"/>
    <line x1="134" y1="125" x2="134" y2="128" stroke="#45475a" stroke-width="1.5"/>
    <line x1="140" y1="125" x2="140" y2="128" stroke="#45475a" stroke-width="1.5"/>
    <line x1="146" y1="125" x2="146" y2="128" stroke="#45475a" stroke-width="1.5"/>
    <!-- Ziggy curled up sleeping -->
    <path d="M137 111 C152 109 154 121 139 121" stroke="#bd93f9" stroke-width="5" stroke-linecap="round" fill="none"/>
    <rect x="76" y="92" width="66" height="30" rx="13" fill="#242938" stroke="#bd93f9" stroke-width="2">
      <animate attributeName="y" values="92;89.5;92" dur="3.4s" repeatCount="indefinite"/>
      <animate attributeName="height" values="30;32.5;30" dur="3.4s" repeatCount="indefinite"/>
    </rect>
    <rect x="122" y="115" width="16" height="7" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
    <rect x="41" y="115" width="15" height="7" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
    <rect x="77" y="115" width="15" height="7" rx="3.5" fill="#242938" stroke="#bd93f9" stroke-width="1.8"/>
    <g>
      <animateTransform attributeName="transform" type="translate" values="0 0; 0 -1; 0 0" dur="3.4s" repeatCount="indefinite"/>
      <polygon points="47,74 45,88 59,85" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <polygon points="91,74 93,88 79,85" fill="#313244" stroke="#bd93f9" stroke-width="2"/>
      <rect x="45" y="85" width="48" height="32" rx="7" fill="#242938" stroke="#bd93f9" stroke-width="2"/>
      <path d="M53 99 Q58 103 63 99" stroke="#8be9fd" stroke-width="2.3" fill="none" stroke-linecap="round"/>
      <path d="M75 99 Q80 103 85 99" stroke="#8be9fd" stroke-width="2.3" fill="none" stroke-linecap="round"/>
      <rect x="66" y="105" width="6" height="4" rx="1" fill="#ff79c6"/>
      <line x1="36" y1="102" x2="45" y2="103" stroke="#6272a4" stroke-width="1.8"/>
      <line x1="36" y1="107" x2="45" y2="106" stroke="#6272a4" stroke-width="1.8"/>
      <line x1="93" y1="103" x2="102" y2="102" stroke="#6272a4" stroke-width="1.8"/>
      <line x1="93" y1="106" x2="102" y2="107" stroke="#6272a4" stroke-width="1.8"/>
    </g>
    <text x="106" y="78" fill="#bd93f9" font-family="{MONO_FONT}" font-size="12" font-weight="bold">z
      <animate attributeName="y" values="80;58" dur="3s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0;1;0" dur="3s" repeatCount="indefinite"/>
    </text>
    <text x="122" y="66" fill="#8be9fd" font-family="{MONO_FONT}" font-size="15" font-weight="bold">Z
      <animate attributeName="y" values="72;48" dur="3s" begin="1.1s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="0;1;0" dur="3s" begin="1.1s" repeatCount="indefinite"/>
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
    <rect x="22" y="42" width="146" height="96" rx="6" fill="#181825" stroke="#313244"/>{sprite_svg}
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
