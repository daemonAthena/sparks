#!/usr/bin/env python3
"""map_commit.py — append a spark's description back into its AZGAAR map note.

Finds the spark, reads its entity type/id and description paragraphs, converts
them to HTML, and appends them to the entity's `note` field in the LATEST map
save for that era. Only the touched JSON section is re-serialized; the save is
replaced atomically (prior timestamped saves remain as backup).

Re-committing is idempotent: any previous "[spark description]" block is
dropped first, so the original hand-written note stays and the description is
refreshed rather than duplicated.

Usage:
  map_commit.py "Cult of the Witch Queen" [--vault DIR] [--dry-run]

Close AZGAAR before committing; reload the map afterwards to see the note.
"""
import argparse
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spark_watch import load_map, jsection, gather_saves, NOTE_SECTIONS

VAULT = os.path.expanduser("~/Documents/Chronicler/Luminara-Chronicler-Vault")
JOIN = "\r\n"
MARKER = "<p><strong>[spark description]</strong></p>"


def find_spark(name, vault):
    base = os.path.join(vault, "sparks")
    if not os.path.isdir(base):
        base = os.path.join(vault, ".sparks")
    if not os.path.isdir(base):
        return None, None
    for root, _d, files in os.walk(base):
        if ".obsidian" in root:
            continue
        for f in files:
            if f.lower() == f"{name}.md".lower():
                p = os.path.join(root, f)
                return p, open(p, encoding="utf-8").read()
    return None, None


def frontmatter(text):
    m = re.match(r"^---\r?\n(.*?)\r?\n---", text, flags=re.S)
    if not m:
        return {}
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm


def description_paragraphs(text):
    paras, cur = [], []
    in_desc = False
    for line in text.splitlines():
        s = line.strip()
        if in_desc and s.startswith("## "):
            break
        if s.startswith("## Description"):
            in_desc = True
            continue
        if not in_desc:
            continue
        if s.startswith(">"):
            c = s.lstrip(">").strip()
            if c:
                cur.append(c)
        elif cur:
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    return paras


def to_html(paras):
    if not paras:
        return ""
    parts = [MARKER]
    for p in paras:
        parts.append(f"<p>{html.escape(p)}</p>")
    return "".join(parts)


def strip_prior(note):
    note = note or ""
    i = note.find(MARKER)
    return note[:i] if i != -1 else note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="spark title (e.g. 'Cult of the Witch Queen')")
    ap.add_argument("--vault", default=VAULT)
    ap.add_argument("--map-data", default=None,
                    help="override the map data directory (default: <vault>/map data)")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would change without writing")
    args = ap.parse_args()

    path, text = find_spark(args.name, args.vault)
    if not path:
        sys.exit(f"no spark named '{args.name}' under sparks/")

    fm = frontmatter(text)
    type_label = fm.get("type")
    eid = fm.get("entity_id")
    era = fm.get("era")
    if not type_label or eid is None:
        sys.exit(f"spark '{args.name}' has no type/entity_id frontmatter; "
                 f"cannot bind to a map entity")

    paras = description_paragraphs(text)
    if not paras:
        sys.exit(f"spark '{args.name}' has no ## Description to commit")

    saves = gather_saves(args.vault, map_root=args.map_data)
    if era not in saves:
        sys.exit(f"no map save folder for era '{era}' (have: {sorted(saves)})")
    folder, save = saves[era]

    sec = {v: k for k, v in NOTE_SECTIONS.items()}.get(type_label)
    if sec is None:
        sys.exit(f"type '{type_label}' has no note-eligible map section")

    parts = load_map(save)
    arr = jsection(parts, sec)
    if arr is None:
        sys.exit(f"section {sec} is not JSON in {os.path.basename(save)}")

    target = None
    for x in arr:
        if isinstance(x, dict) and str(x.get("i")) == str(eid):
            target = x
            break
    if target is None:
        sys.exit(f"no {type_label} entity id {eid} in {os.path.basename(save)}")

    add = to_html(paras)
    new_note = strip_prior(target.get("note")) + add
    target["note"] = new_note
    parts[sec] = json.dumps(arr, ensure_ascii=False, separators=(",", ":"))

    print(f"commit {type_label}:{eid} ({args.name}) -> {os.path.basename(save)}")
    print(f"  {len(paras)} description paragraph(s)")

    if args.dry_run:
        print("  (dry-run) no write")
        return

    tmp = save + ".commit-tmp"
    open(tmp, "wb").write(JOIN.join(parts).encode("utf-8"))
    os.replace(tmp, save)
    print(f"  wrote {save}")


if __name__ == "__main__":
    main()
