#!/usr/bin/env python3
"""infer.py - generate a descriptive excerpt for a city spark.

Reads a city's note parameters (from its Spark file), then asks the dedicated
`loregen` Hermes profile (a free model, isolated from the main profile) to write
a vivid description that INFERS beyond the facts: connects geography, culture,
religion and economy into a coherent sense of place.

Usage:
  infer.py "Eos"                # print the proposed description (no write)
  infer.py "Eos" --write        # write it into the spark as a "## Description" section

The generated text is apocryphal: AI-authored, marked for the author to approve
or rework at knead time. It never invents new proper nouns.
"""
import argparse
import difflib
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

VAULT = os.path.expanduser(
    os.environ.get("SPARKS_VAULT") or "~/Documents/Chronicler/Luminara-Chronicler-Vault")

# --- AI backend -----------------------------------------------------------
# "hermes" (default) shells out to the local hermes CLI; "openai" hits any
# OpenAI-compatible chat/completions endpoint over REST, so the AI interface is
# not tied to a local hermes install.
HERMES = os.environ.get("SPARKS_HERMES", "hermes")
PROFILE = os.environ.get("SPARKS_PROFILE", "")  # empty = hermes's own default profile
AI_BACKEND = os.environ.get("SPARKS_AI", "hermes")
OA_BASE = os.environ.get("SPARKS_AI_BASE_URL", "https://api.openai.com/v1")
OA_KEY = os.environ.get("SPARKS_AI_KEY", "")
OA_MODEL = os.environ.get("SPARKS_AI_MODEL", "")

# --- voice / persona -------------------------------------------------------
# A named markdown description of how the model should write. Override the
# default by dropping a `<name>.md` into VOICES_DIR and passing --voice <name>.
VOICES_DIR = (os.environ.get("SPARKS_VOICES_DIR")
              or os.path.expanduser("~/.local/share/sparks/voices"))
DEFAULT_VOICE = "historian"
HISTORIAN_VOICE = (
    "Write like a historian documenting a settled past: measured, precise, "
    "restrained. Prefer plain declarative sentences; name causes and "
    "consequences; reach for concrete detail over sentiment. Admit uncertainty "
    "rather than inventing. Use a chronicler's vocabulary - reigns, borders, "
    "customs, trade, faith - and let the facts carry the drama. No em dashes."
)

PROMPT = """You are writing the descriptive opening for {subject} in a worldbuilding wiki.

Here is what the author's map and notes establish:

NAME: {name}
AUTHOR'S NOTE: {note}

PARAMETERS:
{ctx}

Write a description (3-5 sentences). Rules:
- Draw connections: {focus}
- Take creative liberties with wording. Make it vivid, concrete and specific.
- Do NOT invent new proper nouns (people, factions, events, other places) beyond those already named above, and do not contradict any fact above.
- Output only the description. No headings, no preamble."""


FRAME = {
    "burg": ("a location", "infer how the geography, culture, religion and "
             "resources shape the place's character, its people and its mood. "
             "Read between the lines and say more than the bare facts state."),
    "state": ("a nation", "infer how its geography, politics, culture, religion, "
              "demographics and resources shape its character and governance. "
              "Read between the lines."),
    "religion": ("a faith", "infer how its belief and deity shape its practice, "
                 "its followers' worldview, and how it holds sway over the major "
                 "cities and the nation that carry it. Read between the lines."),
    "culture": ("a culture", "infer how its way of life and values shape its "
                "people, and what binds the cities and nations that carry it. "
                "Read between the lines."),
    "organization": ("an organization", "infer how it operates, what it wants, "
                     "and how it shapes the people and places around it. Read "
                     "between the lines."),
    "person": ("a person", "infer their role, relationships and motivations, and "
               "how they shape and are shaped by the world around them. Read "
               "between the lines."),
}
DEFAULT_FRAME = ("a subject", "infer the connections among the given facts. "
                 "Read between the lines.")


MERGE_PROMPT = """You are ADDING sentences to the existing description of {subject} in a worldbuilding wiki.

NAME: {name}

EXISTING DESCRIPTION:
{existing}

MAP DATA:
{ctx}

Write ONLY genuinely new sentences that add information or detail NOT already covered above. Rules:
- Write 0-5 sentences. If you have only one genuinely new sentence, write just that one - do not pad, and do not invent filler.
- Do NOT restate or rephrase the existing description or the raw map data (name, population, resources, religion, culture, location).
- Prefer new angles, connections, or concrete details not yet said.
- Do NOT invent new proper nouns. Do not contradict any fact above.
- Output only the new sentences, nothing else."""


RESTRUCTURE_PROMPT = """You are reorganizing an existing worldbuilding description into cleaner paragraphs.

NAME: {name}
EXISTING DESCRIPTION (built up over several passes as a run of sentences):
{existing}

Reorganize these sentences into clean paragraphs grouped by topic. Rules:
- Do NOT add new facts and do NOT remove substantive content.
- Merge redundancy and repetition; improve transitions and flow between sentences.
- Keep the author's wording as much as possible; edit only to group and smooth.
- Aim for paragraphs of roughly 3-6 sentences each.
- Do NOT invent new proper nouns.
- Output only the reorganized description, with a blank line between paragraphs. No headings."""


def sparks_root(vault):
    for name in ("sparks", ".sparks"):
        d = os.path.join(vault, name)
        if os.path.isdir(d):
            return d
    return os.path.join(vault, "sparks")


def locate_spark(name, vault):
    cities = sparks_root(vault)
    if not os.path.isdir(cities):
        return None
    for root, _dirs, files in os.walk(cities):
        if ".obsidian" in root:
            continue
        for f in files:
            if f.lower() == f"{name}.md".lower():
                return os.path.join(root, f)
    return None


def all_spark_names(vault):
    names = set()
    base = sparks_root(vault)
    if not os.path.isdir(base):
        return []
    for root, _dirs, files in os.walk(base):
        if ".obsidian" in root:
            continue
        for f in files:
            if f.endswith(".md"):
                names.add(f[:-3])
    return sorted(names)


def parse_spark(path):
    text = open(path, encoding="utf-8").read()
    note_lines = []
    ctx_lines = []
    in_ctx = False
    type_label = None
    for line in text.splitlines():
        s = line.strip()
        if not in_ctx and s.startswith("type:"):
            type_label = s.split(":", 1)[1].strip()
            continue
        if s.startswith("## Map context"):
            in_ctx = True
            continue
        if in_ctx:
            if s.startswith("- **"):
                ctx_lines.append(s)
            continue
        if s.startswith(">"):
            note_lines.append(s.lstrip("> ").strip())
    return type_label, "\n".join(note_lines), "\n".join(ctx_lines)


def load_voice(name):
    name = (name or DEFAULT_VOICE).strip()
    path = os.path.join(VOICES_DIR, f"{name}.md")
    if os.path.isfile(path):
        text = open(path, encoding="utf-8").read().strip()
        if text:
            return text
    return HISTORIAN_VOICE


def call_model(prompt, model=None):
    if AI_BACKEND == "openai":
        return _call_openai(prompt, model)
    cmd = [HERMES]
    if PROFILE:
        cmd += ["-p", PROFILE]
    if model:
        cmd += ["-m", model]
    cmd += ["-z", prompt]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        sys.exit(f"hermes failed (rc {r.returncode}): {r.stderr.strip()[:400]}")
    return r.stdout.strip()


def _call_openai(prompt, model):
    import json
    import urllib.error
    import urllib.request
    url = OA_BASE.rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": model or OA_MODEL or "gpt-4o-mini",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
    }).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if OA_KEY:
        headers["Authorization"] = f"Bearer {OA_KEY}"
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"openai backend failed ({e.code}): {e.read().decode()[:400]}")
    return data["choices"][0]["message"]["content"].strip()


def _append_blocks(prompt, source, extra, voice):
    if source:
        prompt += (f"\n\nAdditional reference material (draw on it to enrich the "
                   f"description; do not invent beyond it):\n{source}")
    if voice:
        prompt += f"\n\nStyle:\n{voice}"
    if extra:
        prompt += (f"\n\nAdditional direction from the author: {extra}\n"
                   f"Follow this direction while keeping every rule above.")
    return prompt


def describe(name, note, ctx, extra, subject, focus, source, existing, replace,
             model=None, voice=None):
    subject = subject or DEFAULT_FRAME[0]
    focus = focus or DEFAULT_FRAME[1]
    if replace or not existing:
        prompt = PROMPT.format(name=name, note=note or "(none)", ctx=ctx or "(none)",
                               subject=subject, focus=focus)
    else:
        prompt = MERGE_PROMPT.format(name=name, subject=subject,
                                     existing=existing, ctx=ctx or "(none)")
    return call_model(_append_blocks(prompt, source, extra, voice), model=model)


def restructure(name, existing, model=None, voice=None):
    prompt = RESTRUCTURE_PROMPT.format(name=name, existing=existing)
    return call_model(_append_blocks(prompt, None, None, voice), model=model)


DESC_NOTE = ("_AI-generated excerpt (apocryphal): take creative liberties, "
             "approve or rework at knead._")
MAX_SENT = 5  # sentences per paragraph before a merge starts a new one


def split_sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip())
            if s.strip()]


def n_sentences(text):
    return len(split_sentences(text))


def _description_paragraphs(path):
    """Return (head, paragraphs): head is the file up to any '## Description'
    section; paragraphs is the list of already-written description paragraphs."""
    text = open(path, encoding="utf-8").read()
    m = re.search(r"\n## Description\b", text)
    if not m:
        return text.rstrip() + "\n", []
    head = text[:m.start()].rstrip() + "\n"
    body = text[m.start():]
    paragraphs, cur = [], []
    for line in body.splitlines():
        s = line.strip()
        if s.startswith(">"):
            c = s.lstrip(">").strip()
            if c:
                cur.append(c)
        elif cur:
            paragraphs.append("\n".join(cur))
            cur = []
    if cur:
        paragraphs.append("\n".join(cur))
    return head, paragraphs


def _write_paragraphs(path, head, paragraphs):
    lines = ["", "## Description", "", DESC_NOTE, ""]
    for i, p in enumerate(paragraphs):
        if i > 0:
            lines.append("")
        for ln in p.splitlines():
            lines.append(f"> {ln}" if ln.strip() else ">")
    open(path, "w", encoding="utf-8").write(
        head + "\n".join(lines).rstrip() + "\n")


def merge_description(path, head, paragraphs, new_text):
    """Append new sentences into the description; start a new paragraph once a
    paragraph reaches MAX_SENT sentences."""
    for s in split_sentences(new_text):
        if not paragraphs:
            paragraphs.append(s)
        elif n_sentences(paragraphs[-1]) < MAX_SENT:
            paragraphs[-1] = (paragraphs[-1] + " " + s).strip()
        else:
            paragraphs.append(s)
    _write_paragraphs(path, head, paragraphs)


def replace_description(path, head, text):
    _write_paragraphs(path, head, [text.strip()])


STOPWORDS = {
    "the", "of", "and", "a", "an", "for", "but", "or", "yet", "so", "with",
    "from", "into", "that", "this", "these", "those", "they", "them", "their",
    "there", "here", "then", "than", "when", "where", "which", "who", "whom",
    "what", "are", "was", "were", "have", "has", "had", "do", "does", "did",
}


CATEGORY_PREFIXES = {
    "cult", "order", "church", "temple", "shrine", "faith", "sect", "religion",
    "theocracy", "republic", "kingdom", "union", "tribe", "coalition", "empire",
    "dynasty", "house", "clan", "guild", "confederation", "federation",
    "dominion", "principality", "duchy", "county", "barony", "nation",
    "commune", "covenant", "synod", "ministry",
}


def title_term_candidates(title):
    """Candidate grep term lists, most specific first: the full title, then the
    title with its leading category words ("Cult of the", "Theocracy of")
    stripped to the core name, then each significant word alone."""
    full = title.strip().lower()
    words = title.split()
    cut = 0
    while cut < len(words) and (words[cut].lower() in CATEGORY_PREFIXES
                                or words[cut].lower() in STOPWORDS):
        cut += 1
    core = " ".join(w.lower() for w in words[cut:]).strip()
    sig = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", title)
           if w.lower() not in STOPWORDS]
    cands = [full]
    if core and core != full:
        cands.append(core)
    if sig:
        cands.append(sig)
    seen, unique = set(), []
    for c in cands:
        k = tuple(c) if isinstance(c, list) else (c,)
        if k not in seen:
            seen.add(k)
            unique.append(c)
    return unique


def build_discord_source(name, user_id, days, grep_terms):
    """Scrape the DM once and grep it: explicit terms, or title-first then
    generalized. Caps the injected text so a broad match cannot hang the model."""
    import discord_scrape
    dname, _, messages = discord_scrape.export_conversation(user_id, days)
    selected, terms = [], []
    if grep_terms:
        selected, terms = discord_scrape.select_messages(messages, grep_terms)
    else:
        for cand in title_term_candidates(name):
            selected, terms = discord_scrape.select_messages(messages, cand)
            if selected:
                break
    text = discord_scrape.format_text(dname, selected, terms, user_id)
    if len(text) > 25000:
        text = text[:25000].rstrip() + \
            f"\n\n[… truncated; {len(selected)} matching messages]"
    return text


def all_note_names(vault):
    """Titles of canon notes (excluding sparks and other dotdirs)."""
    names = set()
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "sparks"]
        for f in files:
            if f.endswith(".md"):
                names.add(f[:-3])
    return sorted(names)


def find_note(title, vault):
    low = title.strip().lower() + ".md"
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "sparks"]
        for f in files:
            if f.lower() == low:
                return os.path.join(root, f)
    return None


def note_body(path):
    """A canon note's body with any YAML frontmatter stripped."""
    text = open(path, encoding="utf-8").read()
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            text = parts[2]
    return text.strip()


def grep_note(text, terms):
    """Trim a note to the sections/paragraphs mentioning any term; whole note
    when no terms (or no section matches)."""
    terms = [t for t in (terms or []) if t.strip()]
    if not terms:
        return text
    blocks, cur = [], []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            if cur:
                blocks.append("\n".join(cur))
            cur = [line]
        else:
            cur.append(line)
    if cur:
        blocks.append("\n".join(cur))
    kept = [b for b in blocks if any(t.lower() in b.lower() for t in terms)]
    return "\n\n".join(kept).strip() if kept else text


def build_note_source(title, vault, grep_terms):
    """Find a canon note by title, grep-trim it, and format it as reference."""
    path = find_note(title, vault)
    if not path:
        sugg = difflib.get_close_matches(title, all_note_names(vault), n=5,
                                         cutoff=0.5)
        msg = f"error: no canon note named '{title}'"
        if sugg:
            msg += f" (did you mean: {', '.join(sugg)}?)"
        print(msg, file=sys.stderr)
        return None
    trimmed = grep_note(note_body(path), grep_terms)
    return f"# Reference — canon note: {title}\n\n{trimmed}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="city name (e.g. 'Eos')")
    ap.add_argument("--write", action="store_true",
                    help="write the description into the spark (default: print only)")
    ap.add_argument("--replace", action="store_true",
                    help="replace the existing description instead of merging new sentences")
    ap.add_argument("--restructure", action="store_true",
                    help="reorganize the existing description into cleaner paragraphs")
    ap.add_argument("--model", default=None,
                    help="override the model for this invocation")
    ap.add_argument("--voice", default=None,
                    help=f"voice/persona for the prose (default '{DEFAULT_VOICE}'); "
                         f"a markdown file of the same name under the voices dir")
    ap.add_argument("-a", "--add", default=None,
                    help="extra prompt direction for the AI")
    ap.add_argument("--discord", default=None,
                    help="Discord user id: scrape our DM and use it as source material")
    ap.add_argument("--days", type=int, default=7,
                    help="days back to scrape for --discord (default 7)")
    ap.add_argument("--grep", action="append", default=None,
                    help="filter --discord to threads mentioning TERM (repeatable)")
    ap.add_argument("--note", action="append", default=None,
                    help="reference a canon vault note by title (repeatable)")
    ap.add_argument("--vault", default=VAULT)
    args = ap.parse_args()

    path = locate_spark(args.name, args.vault)
    if not path:
        print(f"error: no spark file named '{args.name}'", file=sys.stderr)
        sugg = difflib.get_close_matches(args.name, all_spark_names(args.vault),
                                         n=5, cutoff=0.5)
        if sugg:
            print(f"did you mean: {', '.join(sugg)}?", file=sys.stderr)
        print("hint: `sparks list` shows what's captured; `sparks regenerate` "
              "rebuilds from the map.", file=sys.stderr)
        sys.exit(1)
    type_label, note, ctx = parse_spark(path)
    subject, focus = FRAME.get(type_label, DEFAULT_FRAME)
    head, paragraphs = _description_paragraphs(path)
    existing = "\n\n".join(paragraphs)
    voice = load_voice(args.voice)

    if args.restructure:
        if not paragraphs:
            sys.exit(f"spark '{args.name}' has no description to restructure")
        result = restructure(args.name, existing, args.model, voice)
        print(result)
        if args.write:
            paras = [p.strip() for p in re.split(r"\n{2,}", result) if p.strip()]
            _write_paragraphs(path, head, paras)
            print(f"\n[restructured {path}]")
        return

    source_parts = []
    if args.discord:
        source_parts.append(
            build_discord_source(args.name, args.discord, args.days, args.grep))
    if args.note:
        for t in args.note:
            ns = build_note_source(t, args.vault, args.grep)
            if ns:
                source_parts.append(ns)
    source = "\n\n----\n\n".join(source_parts) if source_parts else None

    desc = describe(args.name, note, ctx, args.add, subject, focus, source,
                    existing=existing, replace=args.replace, model=args.model,
                    voice=voice)
    print(desc)
    if args.write:
        if args.replace:
            replace_description(path, head, desc)
            print(f"\n[replaced {path}]")
        else:
            merge_description(path, head, paragraphs, desc)
            print(f"\n[merged into {path}]")


if __name__ == "__main__":
    main()
