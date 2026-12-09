# sparks

A low-friction worldbuilding pipeline for the Luminara universe. It catches the
author's own notes (from an AZGAAR map and from Discord), stages them as hidden
`.sparks/` files in the story vault, enriches them with map-derived context, and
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

sparks list                  counts + description coverage
sparks timer on|off|show     the 15-min auto-catch timer
```

## Install

### Arch (AUR)

The `PKGBUILD` here is the source of the `sparks-git` AUR package. It installs
`sparks` to `/usr/bin` and the Python library to `/usr/lib/sparks/`.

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
| `SPARKS_DIR`        | where the `.py` library lives          | `~/.local/lib/sparks`, then `/usr/lib/sparks` |
| `SPARKS_VAULT`      | the story vault root                   | `~/Documents/Chronicler/Luminara-Chronicler-Vault` |
| `DISCORD_EXPORTER`  | DiscordChatExporter CLI path           | `~/Programming/Applications/DiscordChatExporter.Cli.linux-x64/…` |
| `PYTHON`            | Python interpreter (must be stdlib)    | `/usr/bin/python3` |

State lives outside the repo, under `~/.local/state/luminara-sparks/` (map and
Discord high-water marks, plus the Discord token at mode 600).

## Dependencies

- **Python 3** (stdlib only — no pip packages).
- **hermes** — the Nous Research agent, for `describe`/`restructure`. Use a
  dedicated `loregen` profile (see `infer.py`); set `--model` or the profile's
  own model for the API.
- **DiscordChatExporter CLI** — for `catch discord` / `scrape`.

## The Obsidian plugin

`obsidian/` holds a pane-view Obsidian plugin (`sparks`) that drives the same
CLI from a sidebar. See `obsidian/README.md` for install and publishing.

## Publishing

- **AUR** — push this repo to GitHub, then submit the `PKGBUILD` to the AUR
  (or maintain it in a separate `sparks-git` AUR repo that pulls this one).
- **Obsidian** — see `obsidian/README.md`; the plugin is published as its own
  repository + release through `obsidianmd/obsidian-releases`.
