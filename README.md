# memorder

**What is your coding agent actually reading?**

Claude Code and OpenCode pick up instructions from all over the place: your home folder, the
project, its parent directories, rules, `@imports`... It's easy to lose track. memorder is a
small terminal app that lays it all out, in load order, and lets you fix things on the spot.

Nothing fancy. No network, no API keys, no AI. Just your files.

## Install

You'll need Linux (WSL is fine) and Python 3.11+.

```sh
git clone https://github.com/VibraTech777/memorder.git
cd memorder
./install.sh
```

Then, from any project:

```sh
memorder              # the current folder
memorder ~/my-project # or any other folder you'd start your agent from
```

No `sudo`, everything goes into `~/.local`. On Debian, Ubuntu or WSL you may need
`sudo apt install python3-venv` first.

Update with `git pull && ./install.sh`, remove with `./install.sh --uninstall`.

Prefer [pipx](https://pipx.pypa.io) or [uv](https://docs.astral.sh/uv/)? Go for it:

```sh
pipx install git+https://github.com/VibraTech777/memorder
uv tool install git+https://github.com/VibraTech777/memorder
```

## Where is the agent?

The top-left panel is a folder explorer. `◉` marks where your (pretend) agent is started: hit
Enter or click another folder to move it, and the reading list below follows. It starts at your
home folder; pick `.. (go up)` to look higher. A yellow `•`
means a folder has instruction files of its own.

For each file you see its place in the queue, whether *both agents* read it or only one, and
why when it isn't obvious.

## Memory files too

Besides the instructions you write, memorder shows what the agents write for themselves:

- **Claude Code:** the auto memory `MEMORY.md` (read last at launch), its topic files and
  subagent memories (read later).
- **OpenCode:** the `memory/` workspace. It only counts if the experimental `home_memory` flag
  is on, and is never loaded at launch.

## Custom agents and commands

Your own agents are listed too, at the bottom: OpenCode's `agents/` folders and Claude Code's
subagents (`.claude/agents/`). They aren't part of the launch order, since their prompt is only
used when the agent is called.

Same for your slash commands (`commands/` and `.claude/commands/`): each one shows the name you
type to run it.

## Getting around

| To... | Do this |
|---|---|
| Open a file | click it, or arrows + Enter |
| Move the agent | click a folder, or arrows + Enter |
| Open/close a folder without moving | click its arrow, or Space |
| Switch agent | click a tab, or left/right arrows on the tabs |
| Jump between panes | Tab |
| Save | Ctrl+S |
| Quit | Ctrl+Q |
| Rescan (outside the editor) | `r` |
| Create a file (outside the editor) | `n` |
| Delete the highlighted file (in the reading list) | `d` or Delete |

Files are listed in load order: what's on top is read first. Numbered files are loaded at launch. Greyed-out ones aren't: either they load
later, when the agent gets near them, or memorder tells you why (excluded, import not
approved, another file won...).

## Your files are safe

Press `n` to create a missing file: pick a usual spot or type your own path. It never
overwrites anything.

Saving is atomic and keeps permissions, line endings and symlinks (the target gets written).
If a file changed on disk while you were editing it, you get asked before anything is
overwritten. Deleting always asks first and can't be undone. For a symlink, only the link is removed.

Some files open read-only: not writable, not UTF-8, mixed line endings or odd line separators.
One caveat: atomic saving breaks *hard* links.

## What it doesn't do (yet)

- It sees the environment variables of the terminal you launch it from, nothing else.
- Claude Code: `--add-dir`, `--setting-sources`, `--settings`, server or MDM managed settings
  and `/etc/claude-code/.claude/rules` are ignored.
- OpenCode: only V2. Remote and MDM configs aren't read.
- Where Claude Code puts user-level *rules* in the order comes from the docs; it hasn't been
  checked against a live session.
- Rules are listed in filesystem order, because that's what Claude Code 2.1.347 does.

Agents change fast. If memorder disagrees with `/context all`, please open an issue with both
lists.

## Hacking on it

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

File discovery lives in `src/memorder/discovery/` and knows nothing about the UI. Tests run
against a fake home and a fake filesystem root, so your real files are never touched.

## License

[GPL-3.0-or-later](LICENSE).

## Author

Made by Cyril. Say hi on [LinkedIn](https://www.linkedin.com/in/cyril-tzaraeff-513a61343/).
