#!/usr/bin/env python3
"""spark_new.py - create a spark stub from scratch (`new`) or by capturing an
existing canon article (`capture`).

Organizations and people aren't AZGAAR entities, so they can't come from
`catch`; they're created here instead, then flow through describe/restructure/
promote like any other spark. `capture` mirrors a canon note's path into the
sparks tree (so promote maps it straight back) and uses the canon body as the
seed note.

Usage:
  spark_new.py new <type> <name> [--note T] [--era E] [--vault V]
  spark_new.py capture <title> [--type T] [--vault V] [--dry-run]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

VAULT = os.path.expanduser(
    os.environ.get("SPARKS_VAULT") or "~/Documents/Chronicler/Luminara-Chronicler-Vault")

ERAS = ("1. Foundation Era", "2. Kingdom Era", "3. Council Era")

# type label -> spark folder (mirrors the canon folder for that type).
TYPE_FOLDER = {
    "person": "Characters",
    "organization": "Organizations",
}

# canon folder name (lowercased) -> type, for capture inference. Kept genre-
# neutral: covers modern/sci-fi names alongside classic fantasy ones.
FOLDER_TO_TYPE = {
    "characters": "person", "people": "person", "peoples": "person",
    "persons": "person", "figures": "person", "individuals": "person",
    "cast": "person",
    "organizations": "organization", "polities": "organization",
    "guilds": "organization", "orders": "organization",
    "factions": "organization", "companies": "organization",
    "corporations": "organization", "syndicates": "organization",
    "institutions": "organization",
}

DESC_NOTE = ("_AI-generated excerpt (apocryphal): take creative liberties, "
             "approve or rework at knead._")


def sparks_root(vault):
    for name in ("sparks", ".sparks"):
        d = os.path.join(vault, name)
        if os.path.isdir(d):
            return d
    return os.path.join(vault, "sparks")


def find_canon_note(title, vault):
    low = title.strip().lower() + ".md"
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "sparks"]
        for f in files:
            if f.lower() == low:
                return os.path.join(root, f)
    return None


def era_and_rel(path, vault):
    rel = os.path.relpath(path, vault)
    parts = rel.split(os.sep)
    era = parts[0] if parts and parts[0] in ERAS else None
    return era, os.sep.join(parts[1:])


def infer_type(rel):
    top = rel.split(os.sep)[0].lower() if rel else ""
    return FOLDER_TO_TYPE.get(top)


def body_without_frontmatter(text):
    if text.startswith("---"):
        idx = text.find("\n---", 3)
        if idx != -1:
            return text[idx + 4:].strip()
    return text.strip()


def write_spark(path, title, type_label, era, source, note):
    lines = [
        "---",
        f"title: {title}",
        "status: spark",
        f"type: {type_label}",
        f"era: {era}",
        f"source: {source}",
        "---",
        "",
    ]
    if note:
        for ln in note.splitlines():
            lines.append(("> " + ln).rstrip())
        lines.append("")
    lines += ["## Description", DESC_NOTE, ""]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write("\n".join(lines).rstrip() + "\n")


def do_new(type_label, name, note, era, vault, dry_run=False):
    if type_label not in TYPE_FOLDER:
        sys.exit(f"unknown type '{type_label}' (have: {', '.join(sorted(TYPE_FOLDER))})")
    if not era:
        sys.exit(f"--era is required for `new` (one of: {', '.join(ERAS)})")
    if era not in ERAS:
        sys.exit(f"unknown era '{era}' (have: {', '.join(ERAS)})")
    folder = TYPE_FOLDER[type_label]
    spark_dir = os.path.join(sparks_root(vault), era, folder)
    path = os.path.join(spark_dir, name + ".md")
    if os.path.exists(path):
        sys.exit(f"spark '{name}' already exists at {path}")
    if dry_run:
        print(f"# would create '{name}' -> {path}")
        return
    write_spark(path, name, type_label, era, "author", note)
    print(f"created {path}")


def do_capture(title, type_label, vault, dry_run):
    canon = find_canon_note(title, vault)
    if not canon:
        sys.exit(f"no canon note named '{title}' (outside sparks/)")
    era, rel = era_and_rel(canon, vault)
    if not era:
        sys.exit(f"canon note '{title}' is not under a known era folder")
    type_label = type_label or infer_type(rel)
    if not type_label:
        sys.exit(
            f"cannot infer the type of '{title}' from folder '{rel.split(os.sep)[0]}' "
            f"- pass --type person|organization")
    note = body_without_frontmatter(open(canon, encoding="utf-8").read())
    spark_dir = os.path.join(sparks_root(vault), era)
    path = os.path.join(spark_dir, rel)
    if os.path.exists(path):
        sys.exit(f"spark '{title}' already exists at {path}")
    if dry_run:
        print(f"# would capture '{title}' -> {path}")
        print(f"# type={type_label} era={era} source=canon")
        print(f"# seed note: {len(note)} chars")
        return
    write_spark(path, title, type_label, era, "canon", note)
    print(f"captured '{title}' -> {path}")


def main():
    ap = argparse.ArgumentParser(prog="spark_new.py")
    sub = ap.add_subparsers(dest="mode", required=True)

    pn = sub.add_parser("new")
    pn.add_argument("type")
    pn.add_argument("name")
    pn.add_argument("--note", default=None)
    pn.add_argument("--era", default=None)
    pn.add_argument("--vault", default=VAULT)
    pn.add_argument("--dry-run", action="store_true")

    pc = sub.add_parser("capture")
    pc.add_argument("title")
    pc.add_argument("--type", default=None)
    pc.add_argument("--vault", default=VAULT)
    pc.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()
    if args.mode == "new":
        do_new(args.type, args.name, args.note, args.era, args.vault, args.dry_run)
    else:
        do_capture(args.title, args.type, args.vault, args.dry_run)


if __name__ == "__main__":
    main()
