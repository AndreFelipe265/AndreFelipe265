#!/usr/bin/env python3
"""Process a Mini-RPG D20 roll triggered by a GitHub Issue and update README.md."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import random
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = REPO_ROOT / "data" / "rpg_state.json"
README_PATH = REPO_ROOT / "README.md"

START_MARKER = "<!-- RPG:START -->"
END_MARKER = "<!-- RPG:END -->"

MAX_HISTORY = 5
MAX_HALL_OF_FAME = 10

TITLE_RE = re.compile(r"^roll\|(warrior|rogue|wizard|sysadmin)$", re.IGNORECASE)
ACTOR_RE = re.compile(r"[^A-Za-z0-9_-]")

# Balanced D&D-style modifiers (Sysadmin gets +1 home-field advantage on Linux/infra)
CLASSES: dict[str, dict[str, Any]] = {
    "warrior": {"name": "Warrior", "icon": "⚔️", "bonus": 3},
    "rogue": {"name": "Rogue", "icon": "🗡️", "bonus": 3},
    "wizard": {"name": "Wizard", "icon": "🪄", "bonus": 3},
    "sysadmin": {"name": "Sysadmin", "icon": "🐧", "bonus": 4},
}

# General dev/infra outcomes per tier
GENERAL_OUTCOMES: dict[str, list[str]] = {
    "nat1": [
        "💀 NAT 1! Ran `rm -rf` in prod instead of staging.",
        "💀 NAT 1! `git push -f main` wiped the sprint.",
        "💀 NAT 1! Pushed `.env` to a public repo. Panic!",
        "💀 NAT 1! Forgot the `WHERE` clause in a `DELETE`.",
    ],
    "fail": [
        "💥 Prod hiccuped — rolled back with cold sweat.",
        "💥 Stuck in dependency hell for three hours.",
        "💥 Tests failed only after merging into `main`.",
        "💥 Classic 'works on my machine' catastrophe.",
    ],
    "partial": [
        "🛡️ Worked, but left 14 warnings and a `TODO`.",
        "🛡️ Hotfix held — barely. Added to tech debt.",
        "🛡️ Bug vanished as soon as you opened the debugger.",
        "🛡️ Deployed with duct tape, coffee, and hope.",
    ],
    "success": [
        "✓ Clean merge, green CI, zero regressions.",
        "✓ Fixed the root cause instead of patching it.",
        "✓ Code review passed with a single LGTM.",
        "✓ System stabilized — uptime stays undefeated.",
    ],
    "epic": [
        "⚡ Dirty 20+! Cut latency in half before lunch.",
        "⚡ Zero-downtime deploy on a Friday afternoon!",
        "⚡ Deleted 400 lines of legacy code — all green.",
        "⚡ Caught a sneaky prod bug before users noticed.",
    ],
    "nat20": [
        "🌟 NAT 20! Built on the first try — zero warnings!",
        "🌟 NAT 20! Friday force-push passed 100% coverage!",
        "🌟 NAT 20! Ping dropped to 0ms and the printer obeyed.",
        "🌟 NAT 20! Your 3-line script saved the whole cluster!",
    ],
}

# Class-specific flavor outcomes combined with GENERAL_OUTCOMES
CLASS_OUTCOMES: dict[str, dict[str, list[str]]] = {
    "warrior": {
        "nat1": [
            "💀 NAT 1! Tried to brute-force prod — tripped the breaker.",
            "💀 NAT 1! Rebooted the wrong node during a demo.",
        ],
        "fail": [
            "💥 Slashed at a memory leak and spawned two more.",
            "💥 Hit the server rack too hard — fans at 100%.",
        ],
        "partial": [
            "🛡️ Restarted the service twice; it calmed down.",
            "🛡️ Tanked a traffic spike with swap on life support.",
        ],
        "success": [
            "✓ Crushed a legacy bug with pure determination.",
            "✓ Refactored the monolith without breaking auth.",
        ],
        "epic": [
            "⚡ Defeated a decade-old deadlock in one commit!",
            "⚡ Held the cluster upright through a 10x spike!",
        ],
        "nat20": [
            "🌟 NAT 20! Percussive maintenance tripled server speed!",
            "🌟 NAT 20! One-shotted the boss bug everyone feared!",
        ],
    },
    "rogue": {
        "nat1": [
            "💀 NAT 1! Tried a sneaky hotfix — locked yourself out.",
            "💀 NAT 1! Bypassed the linter and broke prod silently.",
        ],
        "fail": [
            "💥 Firewall spotted you and dropped every packet.",
            "💥 Caught red-handed pushing without a PR.",
        ],
        "partial": [
            "🛡️ Slipped past CI, though logs got suspicious.",
            "🛡️ Patched the endpoint with a quiet `try/except`.",
        ],
        "success": [
            "✓ Snuck a crisp 5-line fix past the race condition.",
            "✓ Cleared the firewall cleanly with minimal noise.",
        ],
        "epic": [
            "⚡ Found the hidden memory leak before Grafana fired!",
            "⚡ Backported the patch silently in under a minute!",
        ],
        "nat20": [
            "🌟 NAT 20! Shadow-patched prod with zero alerts raised!",
            "🌟 NAT 20! The firewall apologized and opened itself!",
        ],
    },
    "wizard": {
        "nat1": [
            "💀 NAT 1! Cast a cursed regex — ReDoS froze the box.",
            "💀 NAT 1! Summoned an infinite loop that ate all RAM.",
        ],
        "fail": [
            "💥 Lost concentration mid-merge — conflict chaos.",
            "💥 Mispronounced a compiler flag and summoned errors.",
        ],
        "partial": [
            "🛡️ Spell compiled — nobody understands how it works.",
            "🛡️ Stabilized the cache with dark bitwise magic.",
        ],
        "success": [
            "✓ Conjured a clean algorithm on the second try.",
            "✓ Deciphered a cryptic 80-line stack trace.",
        ],
        "epic": [
            "⚡ Rewrote an O(n²) loop to O(n log n) effortlessly!",
            "⚡ Summoned a Nix flake that actually built first go!",
        ],
        "nat20": [
            "🌟 NAT 20! Wrote a flawless regex on the FIRST try!",
            "🌟 NAT 20! Fixed a Heisenbug just by staring at it!",
        ],
    },
    "sysadmin": {
        "nat1": [
            "💀 NAT 1! Edited `sshd_config` remotely — locked out.",
            "💀 NAT 1! Uninstalled Python on a Linux server. Oops.",
        ],
        "fail": [
            "💥 Forgot to reload nginx — chased ghosts for an hour.",
            "💥 It was DNS. It is always DNS.",
        ],
        "partial": [
            "🛡️ Restored from backup — only lost 5 minutes of logs.",
            "🛡️ `systemctl restart` worked, root cause still lurking.",
        ],
        "success": [
            "✓ Diagnosed the socket leak straight from `journalctl`.",
            "✓ Patched kernel, rotated certs, drank coffee.",
        ],
        "epic": [
            "⚡ Zero-downtime DB migration while keeping 99.99% SLA!",
            "⚡ Caught a failing SSD before SMART even blinked!",
        ],
        "nat20": [
            "🌟 NAT 20! Root access, clean logs, 0% packet loss!",
            "🌟 NAT 20! Your 3-line bash script fixed everything!",
        ],
    },
}

TIER_LABELS: dict[str, str] = {
    "nat1": "Critical Fail (Nat 1)",
    "fail": "Fail (DC 10 missed)",
    "partial": "Partial Success (10–14)",
    "success": "Success (15–19)",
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


def escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_rpg_markdown(state: dict[str, Any]) -> str:
    history = state.get("history") or []
    hof = state.get("hall_of_fame") or []
    total_rolls = int(state.get("total_rolls") or 0)

    if not history:
        return "\n".join(
            [
                START_MARKER,
                "> No adventurers yet — click a class above to make the first roll!",
                "",
                "| Adventurer | Class | Roll | Total | Outcome |",
                "| :--- | :--- | :---: | :---: | :--- |",
                "| `—` | — | — | — | Waiting for the first D20... |",
                "",
                "<details>",
                "<summary>🏆 Hall of Fame (0 Nat 20s · 0 total rolls)</summary>",
                "",
                "- No critical `Nat 20` rolled yet. Will you be the first?",
                "",
                "</details>",
                END_MARKER,
            ]
        )

    last = state.get("last_roll") or history[0]
    lines = [
        START_MARKER,
        (
            f"> **Last roll:** `@{last['actor']}` played **{last['icon']} {last['class_name']}** "
            f"and rolled `🎲 {last['d20']} + {last['bonus']} = {last['total']}` — *{last['outcome']}*"
        ),
        "",
        "| Adventurer | Class | Roll | Total | Outcome |",
        "| :--- | :--- | :---: | :---: | :--- |",
    ]

    for row in history[:MAX_HISTORY]:
        lines.append(
            f"| `@{escape_md_cell(row['actor'])}` "
            f"| {row['icon']} {row['class_name']} "
            f"| **{row['d20']}** <sub>+{row['bonus']}</sub> "
            f"| **{row['total']}** "
            f"| {escape_md_cell(row['outcome'])} |"
        )

    roll_word = "roll" if total_rolls == 1 else "rolls"
    lines.extend(
        [
            "",
            "<details>",
            f"<summary>🏆 Hall of Fame ({len(hof)} Nat 20s · {total_rolls} total {roll_word})</summary>",
            "",
        ]
    )

    if hof:
        for entry in hof[:MAX_HALL_OF_FAME]:
            date_part = f" · `{entry['date']}`" if entry.get("date") else ""
            lines.append(
                f"- `@{escape_md_cell(entry['actor'])}` ({entry['icon']} {entry['class_name']}) "
                f"— **{entry['total']}** `NAT 20`{date_part}"
            )
    else:
        lines.append("- No critical `Nat 20` rolled yet. Will you be the first?")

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
        "icon": cls["icon"],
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
        f"### 🎲 Roll for Initiative — @{entry['actor']}\n\n"
        f"- **Class:** {entry['icon']} {entry['class_name']} (`+{entry['bonus']}`)\n"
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
    parser.add_argument("--render-only", action="store_true", help="Re-render README block from JSON")
    parser.add_argument("--comment-out", type=Path, help="Write Issue comment Markdown to file")
    parser.add_argument("--state", type=Path, default=STATE_PATH)
    parser.add_argument("--readme", type=Path, default=README_PATH)
    args = parser.parse_args()

    state = load_state(args.state)

    if args.render_only:
        update_readme_block(args.readme, render_rpg_markdown(state))
        print(f"[rpg] Rendered {args.readme} from {args.state}")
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
            "icon": entry["icon"],
            "total": entry["total"],
            "date": entry["date"],
        }
        state["hall_of_fame"] = [hof_entry, *(state.get("hall_of_fame") or [])][:MAX_HALL_OF_FAME]

    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    update_readme_block(args.readme, render_rpg_markdown(state))

    if args.comment_out:
        args.comment_out.write_text(format_issue_comment(entry), encoding="utf-8")

    print(
        f"[rpg] @{entry['actor']} ({entry['class_name']}) rolled "
        f"{entry['d20']}+{entry['bonus']}={entry['total']} [{entry['tier']}] -> {entry['outcome']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
