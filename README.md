# sparks

A low-friction worldbuilding pipeline for the Luminara universe. It catches the
author's own notes (from an AZGAAR map and from Discord), stages them as hidden
`sparks/` files in the story vault, enriches them with map-derived context, and
— with a single command — turns them into AI-authored prose that the author
approves, reorganizes, and commits back into the map.

The author is the source of truth. The AI is a scribe: it is told to draw
connections and take liberties with wording, but never to invent new proper
nouns. Everything it writes (`## Description`) is apocryphal until promoted.

## Pipeline

1. **catch** — AZGAAR map notes + Discord messages become sparks (diff only).
2. **describe** — AI writes the description; merges new sentences by default.
3. **restructure** — tidies the accumulated sentences into clean paragraphs.
4. **commit** — appends the description back into the AZGAAR map note.
5. **promote** — pastes the description into its canon vault note as the lede.

## Quick start (first run)

```sh
sparks setup          # one-time: writes your config + a default voice
sparks catch map      # pull notes from your AZGAAR map
sparks describe "Eos" # write a description
```

You do **not** need a hermes profile, or even hermes. `sparks setup` asks which
backend you want — **hermes** (your local CLI, any profile you name) or
**openai** (any OpenAI-compatible endpoint). Everything lands in
`~/.local/share/sparks/sparks.env` and can be edited later, or overridden
per-run with `--voice` / `--model`.

## Commands

```
sparks catch                map + Discord → sparks
sparks catch map / discord  one watcher only
sparks regenerate           rebuild all sparks from the map
sparks dryrun               preview what catch would change

sparks describe <X>         write an AI description (merges)
sparks describe <X> -d      print, don't write
sparks describe <X> --replace         regenerate fresh
sparks describe <X> -a 'DIRECTION'    steer the AI
sparks describe <X> --note '<title>'  reference a canon article
sparks describe <X> --discord <id> --days N --grep T   use a DM chat as source

sparks scrape <user-id> --days N --grep T   recover a DM chat
sparks restructure <X>       tidy a description into clean paragraphs
sparks commit <X>            append the description back into the map
sparks promote <X>           paste the description into its canon vault note

sparks list                  counts + description coverage
sparks timer on|off|show     the 15-min auto-catch timer
```

## Install

### Arch (AUR)

The `PKGBUILD` here is the source of the `sparks-git` AUR package. It installs
`sparks` to `/usr/bin` and the Python library to `/usr/share/sparks/`.

```sh
git clone https://aur.archlinux.org/sparks-git.git
cd sparks-git && makepkg -si
```

### Manual (per-user)

```sh
./install.sh            # installs to ~/.local (bin + lib + systemd timer)
# or
PREFIX=/usr ./install.sh
# or
make install PREFIX=~/.local
```

`install.sh` also drops in the systemd **user** timer (`luminara-sparks.timer`)
that runs `sparks catch` every 15 minutes. Enable it with `sparks timer on`.

## Configuration

Everything defaults to the author's own box and can be overridden:

| Env var             | Purpose                                | Default |
|---------------------|----------------------------------------|---------|
| `SPARKS_DIR`        | where the `.py` library lives          | `~/.local/share/sparks`, then `/usr/share/sparks` |
| `SPARKS_VAULT`      | the story vault root                   | `~/Documents/Chronicler/Luminara-Chronicler-Vault` |
| `DISCORD_EXPORTER`  | DiscordChatExporter CLI path           | `~/Programming/Applications/DiscordChatExporter.Cli.linux-x64/…` |
| `PYTHON`            | Python interpreter (must be stdlib)    | `/usr/bin/python3` |
| `SPARKS_AI`         | AI backend: `hermes` (default) or `openai` | `hermes` |
| `SPARKS_AI_BASE_URL`| REST base URL when `SPARKS_AI=openai`  | `https://api.openai.com/v1` |
| `SPARKS_AI_KEY`     | API key when `SPARKS_AI=openai`        | *(unset)* |
| `SPARKS_AI_MODEL`   | default model when `SPARKS_AI=openai`  | *(unset → gpt-4o-mini)* |
| `SPARKS_HERMES`     | hermes binary path                     | `hermes` |
| `SPARKS_PROFILE`    | hermes profile to use                  | `loregen` |
| `SPARKS_VOICES_DIR` | where voice `.md` files live           | `~/.local/share/sparks/voices` |

State lives outside the repo, under `~/.local/state/luminara-sparks/` (map and
Discord high-water marks, plus the Discord token at mode 600).

## File layout

Everything a user generates lives under one directory, `~/.local/share/sparks/`,
so the tool is self-contained and portable:

```
~/.local/bin/sparks                 the executable
~/.local/share/sparks/*.py          the pipeline (data)
~/.local/share/sparks/voices/*.md   voice profiles (defaults seeded on install)
~/.local/share/sparks/sparks.env    your config (written by `sparks setup`)
~/.local/state/luminara-sparks/     runtime state only (high-water marks, Discord token)
```

Convention: any local, user-editable file belongs under `~/.local/share/sparks/`,
and its defaults are seeded there at install / first-run time. `~/.local/state/`
is reserved for transactional state — and the token stays out of `share/`.

## Dependencies

- **Python 3** (stdlib only — no pip packages).
- **hermes** — the Nous Research agent, for `describe`/`restructure`. Use a
  dedicated `loregen` profile (see `infer.py`); set `--model` or the profile's
  own model for the API.
- **DiscordChatExporter CLI** — for `catch discord` / `scrape`.

## Voice / persona

The prose style is controlled by a *voice* — a short markdown description of how
the model should write, injected into every prompt. The default is **historian**
(`voices/historian.md`); it is also copied to
`~/.local/share/sparks/voices/historian.md` where you edit it (live
immediately).

Add another voice by dropping `<name>.md` into that folder and selecting it
with `--voice`:

```sh
sparks describe "Eos" --voice sonnet
sparks describe "Eos" --voice bard -a "make it theatrical"
```

An unknown `--voice` falls back to the built-in historian, so a typo never
breaks a run.

## AI backend / model

The AI call is **not** hard-coded to local hermes. `SPARKS_AI` selects the
backend:

- **`hermes`** (default) — shells out to the local hermes CLI using the
  `loregen` profile; `--model` reaches `hermes -m`.
- **`openai`** — a direct REST call to any OpenAI-compatible
  `chat/completions` endpoint (OpenAI, OpenRouter, a local llama.cpp / vLLM
  server, …). Configure it with `SPARKS_AI_BASE_URL` / `SPARKS_AI_KEY` /
  `SPARKS_AI_MODEL`.

`--model` overrides the model on whichever backend is active:

```sh
SPARKS_AI=openai SPARKS_AI_BASE_URL=http://localhost:8000/v1 \
  SPARKS_AI_MODEL="llama-3.1-8b" sparks describe "Eos" -d
```

## The Obsidian plugin

`obsidian/` holds a pane-view Obsidian plugin (`sparks`) that drives the same
CLI from a sidebar. See `obsidian/README.md` for install and publishing.

## Publishing

- **AUR** — push this repo to GitHub, then submit the `PKGBUILD` to the AUR
  (or maintain it in a separate `sparks-git` AUR repo that pulls this one).
- **Obsidian** — see `obsidian/README.md`; the plugin is published as its own
  repository + release through `obsidianmd/obsidian-releases`.
