#!/usr/bin/env python3
"""promote.py - paste a spark's Description into its canon vault note as the lede.

Maps a spark under <vault>/sparks/<era>/.../<name>.md to the canon note at
<vault>/<era>/.../<name>.md (same structure, minus the sparks/ prefix), and
inserts the spark's Description paragraphs between the note's YAML frontmatter
and its first header, above any existing lede content. Idempotent: the promoted
block is wrapped in HTML-comment markers, and re-promoting replaces just it.

Usage:
  promote.py "Foo" [--vault DIR] [--dry-run]
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

VAULT = os.path.expanduser(
    os.environ.get("SPARKS_VAULT") or "~/Documents/Chronicler/Luminara-Chronicler-Vault")

START = "<!-- sparks:description -->"
END = "<!-- /sparks:description -->"


def find_spark(name, vault):
    base = os.path.join(vault, "sparks")
    if not os.path.isdir(base):
        base = os.path.join(vault, ".sparks")
    if not os.path.isdir(base):
        return None
    low = name.strip().lower() + ".md"
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d != ".obsidian"]
        for f in files:
            if f.lower() == low:
                return os.path.join(root, f)
    return None


def canon_path(spark_path, vault):
    for name in ("sparks", ".sparks"):
        prefix = os.path.join(vault, name) + os.sep
        if spark_path.startswith(prefix):
            return os.path.join(vault, spark_path[len(prefix):])
    return None


def description_paragraphs(path):
    text = open(path, encoding="utf-8").read()
    m = re.search(r"\n## Description\b", text)
    if not m:
        return []
    paragraphs, cur = [], []
    for line in text[m.start():].splitlines():
        s = line.strip()
        if s.startswith(">"):
            c = s.lstrip(">").strip()
            if c:
                cur.append(c)
        elif cur:
            paragraphs.append(" ".join(cur))
            cur = []
    if cur:
        paragraphs.append(" ".join(cur))
    return paragraphs


def split_frontmatter(text):
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return "\n".join(lines[:i + 1]), "\n".join(lines[i + 1:])
    return "", text


def strip_marker(body):
    m = re.search(re.escape(START) + r".*?" + re.escape(END), body, re.DOTALL)
    if m:
        return (body[:m.start()] + body[m.end():]).strip()
    return body.strip()


def promote_existing(text, lede):
    fm, body = split_frontmatter(text)
    body = strip_marker(body)
    lines = body.split("\n")
    hdr = next((i for i, ln in enumerate(lines) if ln.lstrip().startswith("#")), None)
    if hdr is None:
        existing, rest = body, ""
    else:
        existing = "\n".join(lines[:hdr]).strip()
        rest = "\n".join(lines[hdr:]).strip()
    block = START + "\n" + lede + "\n" + END
    inner = "\n\n".join(x for x in (block, existing, rest) if x)
    if fm:
        return fm.rstrip() + "\n\n" + inner + "\n"
    return inner + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--vault", default=VAULT)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    spark_path = find_spark(args.name, args.vault)
    if not spark_path:
        sys.exit(f"no spark named '{args.name}' under sparks/")

    canon = canon_path(spark_path, args.vault)
    if not canon:
        sys.exit(f"cannot map '{spark_path}' to a canon path under the vault")

    paragraphs = description_paragraphs(spark_path)
    if not paragraphs:
        sys.exit(f"spark '{args.name}' has no Description - run `sparks describe` first")

    lede = "\n\n".join(p for p in paragraphs if p)

    if os.path.exists(canon):
        result = promote_existing(open(canon, encoding="utf-8").read(), lede)
    else:
        stext = open(spark_path, encoding="utf-8").read()
        fm, _ = split_frontmatter(stext)
        result = (fm.rstrip() + "\n\n" + lede + "\n").rstrip() + "\n"

    if args.dry_run:
        print(f"# would promote '{args.name}' -> {canon}\n")
        print(result, end="")
    else:
        os.makedirs(os.path.dirname(canon), exist_ok=True)
        open(canon, "w", encoding="utf-8").write(result)
        print(f"promoted '{args.name}' -> {canon}")


if __name__ == "__main__":
    main()
