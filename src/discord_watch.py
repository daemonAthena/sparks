#!/usr/bin/env python3
"""discord_watch.py - catch new Discord messages as Sparks.

Exports a Discord channel since a saved high-water mark, filters to the
author's own messages (configurable), and drops each new message as an
unfiled Spark in <vault>/sparks/_unfiled/. Era routing is a knead-time
decision, so Discord sparks are not era-tagged.

Usage:
  discord_watch.py [--channel ID] [--all-authors] [--baseline] [--dry-run]

  --channel ID     override the watched channel (default: Cecìl's #general).
  --all-authors    capture every author (default: the author's own only).
  --baseline       record a high-water mark at "now", emit nothing (first run).
  --dry-run        report what WOULD change; write nothing.

Secrets / state:
  token  ~/.local/state/luminara-sparks/discord-token.txt   (mode 600)
  state  ~/.local/state/luminara-sparks/discord-state.json
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

VAULT_DEFAULT = os.path.expanduser(
    "~/Documents/Chronicler/Luminara-Chronicler-Vault")
CLI = os.environ.get("DISCORD_EXPORTER") or os.path.expanduser(
    "~/Programming/Applications/DiscordChatExporter.Cli.linux-x64/"
    "DiscordChatExporter.Cli")
TOKEN_FILE = os.path.expanduser(
    "~/.local/state/luminara-sparks/discord-token.txt")
STATE_PATH = os.path.expanduser(
    "~/.local/state/luminara-sparks/discord-state.json")

DEFAULT_CHANNEL = "1531369433665114265"   # 🌕Cecìl's server / #general
AUTHOR_ID = "851805074799198279"          # aelwen. / 🪐Cecìl

DISCORD_EPOCH = 1420070400000  # ms


def read_token():
    if not os.path.exists(TOKEN_FILE):
        sys.exit(f"no token at {TOKEN_FILE}")
    return open(TOKEN_FILE).read().strip()


def now_snowflake():
    ms = int(time.time() * 1000) - DISCORD_EPOCH
    return str(ms << 22)  # low 22 bits zero = earliest id this millisecond


def export_json(channel, after):
    out = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    out.close()
    cmd = [CLI, "export", "-c", channel, "-f", "Json",
           "-o", out.name, "--markdown", "true"]
    if after:
        cmd += ["--after", after]
    env = dict(os.environ)
    env["DISCORD_TOKEN"] = read_token()
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        combined = (r.stderr or "") + (r.stdout or "")
        if "does not contain any messages" in combined:
            return []  # empty window since high-water is a normal no-op
        sys.exit(f"export failed (rc {r.returncode}): {combined.strip()[:400]}")
    try:
        data = json.load(open(out.name, encoding="utf-8"))
    finally:
        os.unlink(out.name)
    return data.get("messages", [])


def load_state(path):
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    json.dump(state, open(tmp, "w", encoding="utf-8"), indent=2, sort_keys=True)
    os.replace(tmp, path)


def sliding_title(content):
    first = next((ln.strip() for ln in content.splitlines() if ln.strip()),
                 "Discord message")
    return first[:48]


def build_spark(msg):
    name = msg["author"].get("nickname") or msg["author"].get("name") or "?"
    content = msg.get("content") or ""
    had_dash = "\u2014" in content
    body = content.replace("\u2014", " - ") if had_dash else content
    title = sliding_title(body) or "Discord message"
    fm = {
        "title": title,
        "status": "spark",
        "source": "discord",
        "author": name,
        "message_id": msg["id"],
        "timestamp": msg.get("timestamp", ""),
        "era": "_unfiled",
    }
    if had_dash:
        fm["em_dash"] = True
    lines = ["---"]
    for k, v in fm.items():
        if v is None:
            continue
        if isinstance(v, bool):
            lines.append(f"{k}: {str(v).lower()}")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append("")
    for ln in body.splitlines():
        lines.append(f"> {ln}" if ln.strip() else ">")
    lines.append("")
    return f"discord-{msg['id']}.md", "\n".join(lines), had_dash


def main():
    argv = sys.argv[1:]
    channel = DEFAULT_CHANNEL
    vault = VAULT_DEFAULT
    state_path = STATE_PATH
    all_authors = "--all-authors" in argv
    baseline = "--baseline" in argv
    dry_run = "--dry-run" in argv

    for i, a in enumerate(argv):
        if a == "--channel" and i + 1 < len(argv):
            channel = argv[i + 1]
        if a == "--vault" and i + 1 < len(argv):
            vault = os.path.expanduser(argv[i + 1])
        if a == "--state" and i + 1 < len(argv):
            state_path = os.path.expanduser(argv[i + 1])

    state = load_state(state_path)
    ch_state = state.get(channel, {})

    if baseline:
        high = now_snowflake()
        if not dry_run:
            state[channel] = {"after": high}
            save_state(state_path, state)
        print(f"BASELINED channel {channel} at high-water {high}, 0 emitted")
        return

    after = ch_state.get("after")
    messages = export_json(channel, after)
    print(f"[{channel}] exported {len(messages)} messages since "
          f"{after or '(beginning)'}")

    # filter + order
    keep = []
    for m in messages:
        if m.get("type") not in (None, "Default"):
            continue
        content = (m.get("content") or "").strip()
        if not content:
            continue
        if not all_authors and m.get("author", {}).get("id") != AUTHOR_ID:
            continue
        keep.append(m)
    keep.sort(key=lambda m: m["id"])

    if dry_run:
        if keep:
            print(f"  (dry-run) would emit {len(keep)} sparks")
        return

    spark_root = os.path.join(vault, "sparks")
    if not os.path.isdir(spark_root) and os.path.isdir(os.path.join(vault, ".sparks")):
        spark_root = os.path.join(vault, ".sparks")
    spark_dir = os.path.join(spark_root, "_unfiled")
    emitted = 0
    dashes = 0
    for m in keep:
        fname, body, had_dash = build_spark(m)
        os.makedirs(spark_dir, exist_ok=True)
        p = os.path.join(spark_dir, fname)
        open(p, "w", encoding="utf-8").write(body)
        emitted += 1
        dashes += 1 if had_dash else 0
        print(f"    + {os.path.relpath(p, vault)}")

    # advance high-water to the latest seen id (captured or not)
    if messages:
        latest = max(m["id"] for m in messages)
        if not ch_state.get("after") or latest > ch_state["after"]:
            ch_state["after"] = latest
    state[channel] = ch_state
    save_state(state_path, state)

    if emitted:
        print(f"EMITTED {emitted} discord sparks, "
              f"{dashes} message(s) had em dashes substituted")
    else:
        print("0 new author messages")


if __name__ == "__main__":
    main()
