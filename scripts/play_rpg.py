#!/usr/bin/env python3
"""Process a Mini-RPG D20 roll triggered by a GitHub Issue, generate rpg-board.svg, and update README.md."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
from pathlib import Path
import random
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = REPO_ROOT / "data" / "rpg_state.json"
BOARD_SVG_PATH = REPO_ROOT / "assets" / "rpg-board.svg"
README_PATH = REPO_ROOT / "README.md"

START_MARKER = "<!-- RPG:START -->"
END_MARKER = "<!-- RPG:END -->"

MAX_HISTORY = 5
MAX_HALL_OF_FAME = 10
MONO_FONT = "'JetBrains Mono', 'Hack', 'Fira Code', 'Noto Sans Mono', ui-monospace, monospace"

TITLE_RE = re.compile(r"^roll\|(warrior|rogue|wizard|sysadmin)$", re.IGNORECASE)
ACTOR_RE = re.compile(r"[^A-Za-z0-9_-]")

# Chosen colors per class (zero emoji icons — pure vector SVGs are used in assets/)
CLASSES: dict[str, dict[str, Any]] = {
    "warrior": {"name": "Warrior", "bonus": 3, "color": "#ff5555"},
    "rogue": {"name": "Rogue", "bonus": 3, "color": "#50fa7b"},
    "wizard": {"name": "Wizard", "bonus": 3, "color": "#bd93f9"},
    "sysadmin": {"name": "Sysadmin", "bonus": 4, "color": "#8be9fd"},
}

TIER_COLORS: dict[str, str] = {
    "nat1": "#ff5555",
    "fail": "#ff79c6",
    "partial": "#8be9fd",
    "success": "#50fa7b",
    "epic": "#bd93f9",
    "nat20": "#f1fa8c",
}

# General dev/infra outcomes per tier (text-only so SVG rendering on GitHub is crisp)
GENERAL_OUTCOMES: dict[str, list[str]] = {
    "nat1": [
        "NAT 1! Ran rm -rf in prod instead of staging.",
        "NAT 1! git push -f main wiped the sprint.",
        "NAT 1! Pushed .env to a public repo. Panic!",
        "NAT 1! Forgot the WHERE clause in a DELETE.",
    ],
    "fail": [
        "Prod hiccuped — rolled back with cold sweat.",
        "Stuck in dependency hell for three hours.",
        "Tests failed only after merging into main.",
        "Classic 'works on my machine' catastrophe.",
    ],
    "partial": [
        "Worked, but left 14 warnings and a TODO.",
        "Hotfix held — barely. Added to tech debt.",
        "Bug vanished when you opened the debugger.",
        "Deployed with duct tape, coffee, and hope.",
    ],
    "success": [
        "Clean merge, green CI, zero regressions.",
        "Fixed the root cause instead of patching it.",
        "Code review passed with a single LGTM.",
        "System stabilized — uptime stays undefeated.",
    ],
    "epic": [
        "Dirty 20+! Cut latency in half before lunch.",
        "Zero-downtime deploy on a Friday afternoon!",
        "Deleted 400 lines of legacy code — all green.",
        "Caught a sneaky prod bug before users noticed.",
    ],
    "nat20": [
        "NAT 20! Built on the first try — zero warnings!",
        "NAT 20! Friday force-push passed 100% coverage!",
        "NAT 20! Ping dropped to 0ms and the printer obeyed.",
        "NAT 20! Your 3-line script saved the whole cluster!",
    ],
}

# Class-specific flavor outcomes combined with GENERAL_OUTCOMES
CLASS_OUTCOMES: dict[str, dict[str, list[str]]] = {
    "warrior": {
        "nat1": [
            "NAT 1! Brute-forced prod — tripped the breaker.",
            "NAT 1! Rebooted the wrong node during a demo.",
        ],
        "fail": [
            "Slashed at a memory leak and spawned two more.",
            "Hit the server rack too hard — fans at 100%.",
        ],
        "partial": [
            "Restarted the service twice; it calmed down.",
            "Tanked a traffic spike with swap on life support.",
        ],
        "success": [
            "Crushed a legacy bug with pure determination.",
            "Refactored the monolith without breaking auth.",
        ],
        "epic": [
            "Defeated a decade-old deadlock in one commit!",
            "Held the cluster upright through a 10x spike!",
        ],
        "nat20": [
            "NAT 20! Percussive maintenance tripled speed!",
            "NAT 20! One-shotted the boss bug everyone feared!",
        ],
    },
    "rogue": {
        "nat1": [
            "NAT 1! Sneaky hotfix locked yourself out.",
            "NAT 1! Bypassed the linter and broke prod.",
        ],
        "fail": [
            "Firewall spotted you and dropped every packet.",
            "Caught red-handed pushing without a PR.",
        ],
        "partial": [
            "Slipped past CI, though logs got suspicious.",
            "Patched the endpoint with a quiet try/except.",
        ],
        "success": [
            "Snuck a 5-line fix past the race condition.",
            "Cleared the firewall cleanly with zero noise.",
        ],
        "epic": [
            "Found the hidden leak before Grafana fired!",
            "Backported the patch silently under a minute!",
        ],
        "nat20": [
            "NAT 20! Shadow-patched prod with zero alerts!",
            "NAT 20! The firewall apologized and opened!",
        ],
    },
    "wizard": {
        "nat1": [
            "NAT 1! Cursed regex triggered ReDoS freeze.",
            "NAT 1! Summoned an infinite loop that ate RAM.",
        ],
        "fail": [
            "Lost concentration mid-merge — conflict chaos.",
            "Wrong compiler flag summoned a wall of errors.",
        ],
        "partial": [
            "Spell compiled — nobody knows how it works.",
            "Stabilized the cache with dark bitwise magic.",
        ],
        "success": [
            "Conjured a clean algorithm on the second try.",
            "Deciphered a cryptic 80-line stack trace.",
        ],
        "epic": [
            "Rewrote an O(n^2) loop to O(n log n) easily!",
            "Summoned a Nix flake that built first go!",
        ],
        "nat20": [
            "NAT 20! Wrote a flawless regex FIRST try!",
            "NAT 20! Fixed a Heisenbug just staring at it!",
        ],
    },
    "sysadmin": {
        "nat1": [
            "NAT 1! Edited sshd_config remotely — locked out.",
            "NAT 1! Uninstalled Python on a Linux server.",
        ],
        "fail": [
            "Forgot to reload nginx — chased ghosts.",
            "It was DNS. It is always DNS.",
        ],
        "partial": [
            "Restored backup — lost only 5 min of logs.",
            "systemctl restart worked; root cause lurks.",
        ],
        "success": [
            "Found the socket leak straight in journalctl.",
            "Patched kernel, rotated certs, drank coffee.",
        ],
        "epic": [
            "Zero-downtime DB migration, 99.99% SLA kept!",
            "Caught a failing SSD before SMART blinked!",
        ],
        "nat20": [
            "NAT 20! Root access, clean logs, 0% loss!",
            "NAT 20! Your 3-line bash script fixed it all!",
        ],
    },
}

TIER_LABELS: dict[str, str] = {
    "nat1": "Critical Fail (Nat 1)",
    "fail": "Fail (DC 10 missed)",
    "partial": "Partial Success (10-14)",
    "success": "Success (15-19)",
    "epic": "Epic Success (20+)",
    "nat20": "Critical Success (Nat 20)",
}


def classify_roll(d20: int, total: int) -> str:
    """Balanced D&D-inspired DC classification across all classes."""
    if d20 == 1:
        return "nat1"
    if d20 == 20:
        return "nat20"
    if total <= 9:
        return "fail"
    if total <= 14:
        return "partial"
    if total <= 19:
        return "success"
    return "epic"


def sanitize_actor(actor: str) -> str:
    cleaned = ACTOR_RE.sub("", actor.strip())
    return cleaned[:39] or "adventurer"


def truncate_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"total_rolls": 0, "last_roll": None, "history": [], "hall_of_fame": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "total_rolls": int(data.get("total_rolls") or 0),
                "last_roll": data.get("last_roll"),
                "history": list(data.get("history") or []),
                "hall_of_fame": list(data.get("hall_of_fame") or []),
            }
    except (json.JSONDecodeError, ValueError):
        pass
    return {"total_rolls": 0, "last_roll": None, "history": [], "hall_of_fame": []}


def build_rpg_board_svg(state: dict[str, Any]) -> str:
    history = (state.get("history") or [])[:MAX_HISTORY]
    hof = state.get("hall_of_fame") or []
    total_rolls = int(state.get("total_rolls") or 0)

    row_count = max(1, len(history))
    row_height = 28
    base_top = 102
    height = max(142, base_top + row_count * row_height + 16)
    roll_word = "roll" if total_rolls == 1 else "rolls"
    stats_label = f"{total_rolls} total {roll_word} · {len(hof)} Nat 20"

    rows_svg: list[str] = []
    if not history:
        y = base_top + 18
        rows_svg.append(
            f'  <text x="24" y="{y}" fill="#6272a4" font-family="{MONO_FONT}" font-size="12" '
            f'font-style="italic">No adventurers yet — click a class above to roll the first D20.</text>'
        )
    else:
        for idx, row in enumerate(history):
            y_top = base_top + idx * row_height
            y_text = y_top + 17
            cls_key = str(row.get("class_key") or "warrior").lower()
            cls_color = CLASSES.get(cls_key, CLASSES["warrior"])["color"]
            cls_name = html.escape(str(row.get("class_name") or cls_key.title()))
            tier = str(row.get("tier") or "success")
            tier_color = TIER_COLORS.get(tier, "#cdd6f4")

            if idx == 0:
                rows_svg.append(
                    f'  <rect x="18" y="{y_top}" width="764" height="24" rx="4" fill="#bd93f9" fill-opacity="0.09"/>'
                )
            elif idx % 2 == 0:
                rows_svg.append(
                    f'  <rect x="18" y="{y_top}" width="764" height="24" rx="4" fill="#181825" fill-opacity="0.5"/>'
                )

            actor_txt = html.escape("@" + truncate_text(str(row.get("actor") or "adventurer"), 19))
            roll_txt = html.escape(f"{row.get('d20')}+{row.get('bonus')}={row.get('total')}")
            outcome_raw = str(row.get("outcome") or "").lstrip("💀💥🛡️✓⚡🌟 ").strip()
            outcome_txt = html.escape(truncate_text(outcome_raw, 49))
            outcome_fill = tier_color if tier in ("nat1", "nat20") else "#cdd6f4"

            rows_svg.append(
                f'  <text x="24" y="{y_text}" fill="{"#f8f8f2" if idx == 0 else "#cdd6f4"}" '
                f'font-family="{MONO_FONT}" font-size="12">{actor_txt}</text>'
            )
            rows_svg.append(
                f'  <text x="200" y="{y_text}" fill="{cls_color}" font-family="{MONO_FONT}" '
                f'font-size="12" font-weight="bold">{cls_name}</text>'
            )
            rows_svg.append(
                f'  <text x="286" y="{y_text}" fill="{tier_color}" font-family="{MONO_FONT}" '
                f'font-size="12" font-weight="bold">{roll_txt}</text>'
            )
            rows_svg.append(
                f'  <text x="366" y="{y_text}" fill="{outcome_fill}" font-family="{MONO_FONT}" '
                f'font-size="12">{outcome_txt}</text>'
            )

    rows_joined = "\n".join(rows_svg)

    return f"""<svg width="800" height="{height}" viewBox="0 0 800 {height}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <radialGradient id="rpgPurpleGlow" cx="92%" cy="92%" r="60%">
      <stop offset="0%" stop-color="#bd93f9" stop-opacity="0.22"/>
      <stop offset="45%" stop-color="#6b21a8" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#1e1e2e" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="rpgCachyGlow" cx="16%" cy="38%" r="38%">
      <stop offset="0%" stop-color="#00aa88" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#1e1e2e" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- Window frame & radial glows identical to terminal.svg and pet.svg -->
  <rect x="2" y="2" width="796" height="{height - 4}" rx="8" fill="#1e1e2e"/>
  <rect x="2" y="2" width="796" height="{height - 4}" rx="8" fill="url(#rpgPurpleGlow)"/>
  <rect x="2" y="2" width="796" height="{height - 4}" rx="8" fill="url(#rpgCachyGlow)"/>
  <rect x="2" y="2" width="796" height="{height - 4}" rx="8" fill="none" stroke="#45475a" stroke-width="1.5"/>

  <!-- KDE Plasma titlebar identical to terminal.svg -->
  <path d="M2 10C2 5.58172 5.58172 2 10 2H790C794.418 2 798 5.58172 798 10V36H2V10Z" fill="#181825"/>
  <line x1="2" y1="36" x2="798" y2="36" stroke="#bd93f9" stroke-width="1.2" opacity="0.6"/>
  <text x="400" y="23" text-anchor="middle" fill="#bd93f9" font-family="{MONO_FONT}" font-size="12">andrefelipe@linux: ~/rpg</text>

  <!-- KDE Breeze window buttons -->
  <path d="M717 16.5L722 21.5L727 16.5" stroke="#cdd6f4" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M743 21.5L748 16.5L753 21.5" stroke="#cdd6f4" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="774" cy="19" r="9" fill="#313244" opacity="0.8"/>
  <path d="M770 15L778 23M778 15L770 23" stroke="#f8f8f2" stroke-width="1.6" stroke-linecap="round"/>

  <!-- Prompt & stats -->
  <text x="24" y="61" font-family="{MONO_FONT}" font-size="12.5">
    <tspan fill="#50fa7b" font-weight="bold">andrefelipe</tspan><tspan fill="#6272a4">@</tspan><tspan fill="#bd93f9" font-weight="bold">linux</tspan><tspan fill="#6272a4">:~$ </tspan><tspan fill="#f8f8f2" font-weight="bold">cat ~/rpg/history.log</tspan>
  </text>
  <text x="776" y="61" text-anchor="end" fill="#6272a4" font-family="{MONO_FONT}" font-size="12">{html.escape(stats_label)}</text>

  <!-- Column headers -->
  <text x="24" y="88" fill="#6272a4" font-family="{MONO_FONT}" font-size="11.5" font-weight="bold">ADVENTURER</text>
  <text x="200" y="88" fill="#6272a4" font-family="{MONO_FONT}" font-size="11.5" font-weight="bold">CLASS</text>
  <text x="286" y="88" fill="#6272a4" font-family="{MONO_FONT}" font-size="11.5" font-weight="bold">ROLL</text>
  <text x="366" y="88" fill="#6272a4" font-family="{MONO_FONT}" font-size="11.5" font-weight="bold">OUTCOME</text>
  <line x1="24" y1="96" x2="776" y2="96" stroke="#313244" stroke-width="1"/>

{rows_joined}
</svg>
"""


def write_versioned_board(board_dir: Path, state: dict[str, Any]) -> str:
    """Remove old rpg-board*.svg files and write a fresh uniquely-named SVG to bypass GitHub CDN cache."""
    board_dir.mkdir(parents=True, exist_ok=True)
    for old_file in board_dir.glob("rpg-board*.svg"):
        old_file.unlink()
    total_rolls = int(state.get("total_rolls") or 0)
    filename = f"rpg-board-{total_rolls}.svg"
    (board_dir / filename).write_text(build_rpg_board_svg(state), encoding="utf-8")
    return filename


def render_rpg_markdown(state: dict[str, Any], board_filename: str) -> str:
    hof = state.get("hall_of_fame") or []
    total_rolls = int(state.get("total_rolls") or 0)
    roll_word = "roll" if total_rolls == 1 else "rolls"

    lines = [
        START_MARKER,
        '<p align="center">',
        f'  <img width="100%" src="./assets/{board_filename}" alt="RPG History Board" />',
        "</p>",
        "",
        "<details>",
        f"<summary>Hall of Fame ({len(hof)} Nat 20s · {total_rolls} total {roll_word})</summary>",
        "",
    ]

    if hof:
        for entry in hof[:MAX_HALL_OF_FAME]:
            date_part = f" · `{entry['date']}`" if entry.get("date") else ""
            lines.append(
                f"- `@{entry['actor']}` ({entry['class_name']}) — **{entry['total']}** `NAT 20`{date_part}"
            )
    else:
        lines.append("- No critical `NAT 20` rolled yet. Will you be the first?")

    lines.extend(["", "</details>", END_MARKER])
    return "\n".join(lines)


def update_readme_block(readme_path: Path, block: str) -> None:
    content = readme_path.read_text(encoding="utf-8")
    if START_MARKER not in content or END_MARKER not in content:
        raise ValueError(f"Could not find {START_MARKER} / {END_MARKER} in {readme_path}")
    start_idx = content.index(START_MARKER)
    end_idx = content.index(END_MARKER) + len(END_MARKER)
    updated = content[:start_idx] + block + content[end_idx:]
    readme_path.write_text(updated, encoding="utf-8")


def perform_roll(cls_key: str, actor: str, forced_d20: int | None = None) -> dict[str, Any]:
    cls = CLASSES[cls_key]
    d20 = forced_d20 if forced_d20 is not None else random.randint(1, 20)
    total = d20 + int(cls["bonus"])
    tier = classify_roll(d20, total)
    pool = GENERAL_OUTCOMES[tier] + CLASS_OUTCOMES[cls_key][tier]
    outcome = random.choice(pool)
    now = dt.datetime.now(dt.timezone.utc)
    return {
        "actor": sanitize_actor(actor),
        "class_key": cls_key,
        "class_name": cls["name"],
        "d20": d20,
        "bonus": int(cls["bonus"]),
        "total": total,
        "tier": tier,
        "tier_label": TIER_LABELS[tier],
        "outcome": outcome,
        "date": now.strftime("%Y-%m-%d"),
    }


def format_issue_comment(entry: dict[str, Any]) -> str:
    return (
        f"### Roll for Initiative — @{entry['actor']}\n\n"
        f"- **Class:** {entry['class_name']} (`+{entry['bonus']}`)\n"
        f"- **Roll:** `{entry['d20']}` + `{entry['bonus']}` = **`{entry['total']}`** (*{entry['tier_label']}*)\n"
        f"- **Outcome:** {entry['outcome']}\n\n"
        f"<sub>Updated automatically on the profile README. Thanks for playing!</sub>\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Process Mini-RPG D20 roll.")
    parser.add_argument("--title", default=os.environ.get("ISSUE_TITLE") or "")
    parser.add_argument("--actor", default=os.environ.get("GITHUB_ACTOR") or "")
    parser.add_argument("--class", dest="cls_key", choices=tuple(CLASSES.keys()))
    parser.add_argument("--d20", type=int, choices=range(1, 21), help="Force D20 value for tests")
    parser.add_argument("--render-only", action="store_true", help="Re-render board SVG & README from JSON")
    parser.add_argument("--comment-out", type=Path, help="Write Issue comment Markdown to file")
    parser.add_argument("--state", type=Path, default=STATE_PATH)
    parser.add_argument("--board", type=Path, default=BOARD_SVG_PATH)
    parser.add_argument("--readme", type=Path, default=README_PATH)
    args = parser.parse_args()

    state = load_state(args.state)

    if args.render_only:
        board_filename = write_versioned_board(args.board.parent, state)
        update_readme_block(args.readme, render_rpg_markdown(state, board_filename))
        print(f"[rpg] Rendered {args.board.parent / board_filename} and {args.readme} from {args.state}")
        return 0

    cls_key = args.cls_key
    if not cls_key:
        match = TITLE_RE.match((args.title or "").strip())
        if not match:
            print(f"[rpg] Ignored invalid issue title: {args.title!r}")
            return 2
        cls_key = match.group(1).lower()

    entry = perform_roll(cls_key, args.actor or "adventurer", forced_d20=args.d20)
    state["total_rolls"] = int(state.get("total_rolls") or 0) + 1
    state["last_roll"] = entry
    state["history"] = [entry, *(state.get("history") or [])][:MAX_HISTORY]

    if entry["tier"] == "nat20":
        hof_entry = {
            "actor": entry["actor"],
            "class_name": entry["class_name"],
            "total": entry["total"],
            "date": entry["date"],
        }
        state["hall_of_fame"] = [hof_entry, *(state.get("hall_of_fame") or [])][:MAX_HALL_OF_FAME]

    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    board_filename = write_versioned_board(args.board.parent, state)
    update_readme_block(args.readme, render_rpg_markdown(state, board_filename))

    if args.comment_out:
        args.comment_out.write_text(format_issue_comment(entry), encoding="utf-8")

    print(
        f"[rpg] @{entry['actor']} ({entry['class_name']}) rolled "
        f"{entry['d20']}+{entry['bonus']}={entry['total']} [{entry['tier']}] -> {entry['outcome']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
