#!/usr/bin/env python3
"""discord_scrape.py - recover a DM conversation with another user.

Finds the DM channel for a Discord user, exports messages over a time window,
and prints them oldest -> newest. With --grep, it prints only the conversation
threads that mention the term(s), each expanded out to natural topic
boundaries (a run of messages uninterrupted by >= --gap minutes of silence),
so a matched fact comes with the full exchange around it, not a fixed window.

Usage:
  discord_scrape.py --user USER_ID [--days N] [--grep TERM ...] [--gap M]
                    [--channel DM_ID]

  --user USER_ID    the other participant's Discord id.
  --days N          look back N days (default 7; 0 = entire history).
  --grep TERM       only show threads mentioning TERM (case-insensitive; repeatable).
  --gap M           minutes of silence that split topics (default 60).
  --channel DM_ID   skip discovery; export this DM channel id directly.

Token: ~/.local/state/luminara-sparks/discord-token.txt (mode 600).
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta

from discord_watch import (DISCORD_EPOCH, AUTHOR_ID, read_token, export_json)

API = "https://discord.com/api/v10"


def find_dm(user_id):
    req = urllib.request.Request(
        f"{API}/users/@me/channels",
        headers={"Authorization": read_token(),
                 "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) "
                               "AppleWebKit/537.36 Chrome/120.0"})
    with urllib.request.urlopen(req) as r:
        chs = json.load(r)
    for c in chs:
        if c.get("type") != 1:  # 1 = DM
            continue
        for rc in (c.get("recipients") or []):
            if rc.get("id") == user_id:
                name = rc.get("global_name") or rc.get("username") or "?"
                return c["id"], name
    return None, None


def days_ago_snowflake(days):
    ms = int((time.time() - days * 86400) * 1000) - DISCORD_EPOCH
    return str(ms << 22)


def _ts(msg):
    s = (msg.get("timestamp") or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _matches(content, term):
    """Case-insensitive match: substring for phrases, word-boundary for words."""
    c = content.lower()
    t = term.lower()
    if " " in t:
        return t in c
    return re.search(r"\b" + re.escape(t) + r"\b", c) is not None


def grep_runs(messages, terms, gap_minutes):
    """Maximal time-contiguous runs of messages mentioning any term.

    A run breaks where two adjacent messages sit >= gap_minutes apart, so each
    run is a complete exchange (the topic is 'finished'), not a fixed window.
    Overlapping/adjacent runs are merged. Returns [(lo, hi), ...] inclusive.
    """
    matched = [i for i, m in enumerate(messages)
               if any(_matches(m.get("content") or "", t) for t in terms)]
    if not matched:
        return []
    runs = []
    for i in matched:
        lo = hi = i
        while lo > 0:
            a, b = _ts(messages[lo - 1]), _ts(messages[lo])
            if a and b and (b - a) <= timedelta(minutes=gap_minutes):
                lo -= 1
            else:
                break
        while hi < len(messages) - 1:
            a, b = _ts(messages[hi]), _ts(messages[hi + 1])
            if a and b and (b - a) <= timedelta(minutes=gap_minutes):
                hi += 1
            else:
                break
        runs.append((lo, hi))
    merged = []
    for lo, hi in sorted(runs):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def export_conversation(user_id, days=7, channel=None):
    """Find + export the DM once. Returns (name, channel_id, messages)."""
    name = str(user_id)
    if not channel:
        channel, name = find_dm(user_id)
        if not channel:
            raise SystemExit(f"no DM channel found for user {user_id}")
    after = days_ago_snowflake(days) if days > 0 else None
    messages = export_json(channel, after)
    keep = [m for m in messages
            if m.get("type") in (None, "Default")
            and (m.get("content") or "").strip()]
    keep.sort(key=lambda m: m["id"])
    return name, channel, keep


def select_messages(messages, grep, gap_minutes=60):
    """Filter messages to topic threads matching `grep` (list of terms).

    Returns (selected_list, terms). With no grep terms, returns all messages.
    """
    terms = [t for t in (grep or []) if t.strip()]
    if not terms:
        return messages, []
    runs = grep_runs(messages, terms, gap_minutes)
    selected = [messages[i] for lo, hi in runs for i in range(lo, hi + 1)]
    return selected, terms


def _author_of(msg, target_id, target_name):
    aid = msg.get("author", {}).get("id")
    if aid == AUTHOR_ID:
        return "You"
    if aid == target_id and target_name:
        return target_name
    a = msg.get("author", {})
    return (a.get("globalName") or a.get("nickname") or a.get("name")
            or a.get("global_name") or a.get("username") or "?")


def format_text(name, selected, terms, target_id):
    """Render the selected messages as readable text."""
    lines = []
    if terms:
        lines.append(f"# DM with {name} / topic threads for: {', '.join(terms)} "
                     f"/ {len(selected)} messages")
    else:
        lines.append(f"# DM with {name} / {len(selected)} messages")
    lines.append("")
    for m in selected:
        who = _author_of(m, target_id, name)
        ts = (m.get("timestamp") or "")[:16].replace("T", " ")
        content = (m.get("content") or "").strip()
        lines.append(f"[{ts}] {who}: {content}")
        lines.append("")
    return "\n".join(lines)


def scrape(user_id, days=7, grep=None, gap_minutes=60, channel=None):
    """Return the formatted conversation text (grep-filtered when terms given)."""
    name, channel, messages = export_conversation(user_id, days, channel)
    selected, terms = select_messages(messages, grep, gap_minutes)
    return format_text(name, selected, terms, user_id)


def main():
    argv = sys.argv[1:]
    user = None
    days = 7
    channel = None
    gap = 60
    grep = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--user" and i + 1 < len(argv):
            user = argv[i + 1]
            i += 2
        elif a == "--days" and i + 1 < len(argv):
            days = int(argv[i + 1])
            i += 2
        elif a == "--channel" and i + 1 < len(argv):
            channel = argv[i + 1]
            i += 2
        elif a == "--gap" and i + 1 < len(argv):
            gap = int(argv[i + 1])
            i += 2
        elif a == "--grep" and i + 1 < len(argv):
            grep.append(argv[i + 1])
            i += 2
        else:
            i += 1

    if not user and not channel:
        sys.exit("usage: discord_scrape.py --user USER_ID [--days N] "
                 "[--grep TERM ...] [--channel DM_ID]")

    print(scrape(user_id=user, days=days, grep=grep or None,
                 gap_minutes=gap, channel=channel))


if __name__ == "__main__":
    main()
