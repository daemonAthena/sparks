# sparks — Obsidian plugin

A right-sidebar pane that drives the `sparks` CLI from inside Obsidian:
**Describe**, **Restructure**, and **Commit to map**, with context-sensitive
fields (a voice/persona dropdown, replace, extra direction, canon-note
references, an optional Discord scrape with user id / days / grep), plus a
**Dry run** preview.

Requires the `sparks` CLI (see the repo root `README.md`) and `isDesktopOnly`
(no mobile — it shells out).

## Manual install

Copy the three files into your story vault:

```
cp manifest.json main.js styles.css <vault>/.obsidian/plugins/sparks/
```

Reload Obsidian, then **Settings → Community plugins → enable "Sparks"**.
If you also open `sparks/` as its own vault, copy them into
`<vault>/sparks/.obsidian/plugins/sparks/` too — the plugin auto-detects that
it is running inside the staging vault and points at the parent.

## Settings

- **sparks command** — absolute path to the CLI (default `/home/lilith/.local/bin/sparks`).
- **Canon vault** — where `sparks/` and canon articles live.
- **Map files** — the `map data` directory for "Commit to map".
- **Default days back** / **default grep** — prefill for the Discord filter.
- **Model** — model id passed via `--model` (blank = the profile / backend default).
- **Voice** (pane dropdown) — prose style / persona. The **gear** button beside
  it opens a small manager: create, select, edit, and delete voice profiles
  (plain `.md` files under `~/.local/share/sparks/voices/`; default: historian).

## Publishing to the Obsidian community

The plugin needs to be its **own** repository (Obsidian fetches `main.js` +
`manifest.json` from a release at the repo root — a subfolder of a monorepo
does not work cleanly). The `obsidian/` folder here is the source of truth;
publish it like this:

1. Create a dedicated repo (e.g. `obsidian-sparks`) with `main.js`,
   `manifest.json`, and `styles.css` at the root.
2. Bump `manifest.json` → `"version"`, commit, and tag a release:
   ```sh
   git tag 0.1.0 && git push --tags
   ```
   then publish a **GitHub release** for that tag (`main.js`, `manifest.json`,
   `styles.css` attached, or just the repo archive).
3. Fork `obsidianmd/obsidian-releases` and add one entry to
   `community-plugins.json`:
   ```json
   {
     "id": "sparks",
     "name": "Sparks",
     "author": "Cecìl",
     "description": "Run the sparks worldbuilding CLI from a sidebar pane.",
     "repo": "YOUR-GITHUB/sparks"
   }
   ```
4. Open a PR. Once merged, the plugin is installable from the in-app
   Community plugins browser under "Sparks".

Until the community PR merges, you (and anyone you share it with) can install
by copying the three files into `.obsidian/plugins/sparks/` per "Manual
install" above.
