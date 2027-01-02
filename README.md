# AgentSuite

The shared `AGENTS.md`, skills and tools for Sean's repos. A personal project built almost entirely with Claude Code. [Copying and third-party notices](NOTICE.md)

- [AGENTS.md](AGENTS.md): the working agreements every project loads. It also loads `AgentSuitePrivate/AGENTS.md` when that private repository is checked out beside this one; without it, nothing changes.
- [ci.md](ci.md): the quiet-CI contract for GitHub Actions.
- [palettes.md](palettes.md): the light/dark colour palette every app keeps, and how it is checked.
- [lists.md](lists.md): how pages of folders, sections and items are laid out, in indents, text sizes and circles.
- [wide.md](wide.md): how an app is laid out on a computer: the sidebar and its navigator, the pane on the right, defaults, and how menus and windows behave.
- [skills/](skills/README.md): shared and vendored skills.

## Tech stack

Python 3.10+ scripts with no packages to install; the checks also need Bash and Node. Nothing to build.

## Install or update a consumer

```sh
python3 tools/install.py repo ../MindSuite   # --dry-run first, --check later
python3 tools/install.py hook ~/.claude      # reply-length hook (AGENTSUITE_BREVITY_MODE=block|off)
python3 tools/install.py codex ~/.codex      # materialize global guidance; --check reports drift
```

`repo` writes the shared reference into `AGENTS.md`, replaces old installer-managed copies, and adds `@AGENTS.md` to `CLAUDE.md`. It preserves local instructions and copies the skills to `.agents/skills` and `.claude/skills`.

`codex` refreshes the generated block in the global `AGENTS.md`. Keep machine rules outside that block. The installer adopts the old hand-copied mirror when its shared rules match the baseline and retains its machine section. The primary checkout’s offline check reports drift in an existing managed Codex mirror without editing it.

## Tools

```sh
python3 -B tools/check.py                         # offline checks: guidance, skills, links, bootstrap, tests
python3 -B tools/check-agent-baselines.py <repo>   # check this checkout's shared references; --write repairs
python3 -B tools/stale-assets.py                  # build output of projects idle for 24 hours (read-only)
python3 tools/check-workflows.py <repo>          # quiet-CI contract
python3 tools/check-palette.py <app>            # palette/palette.json: format, contrast (--json, --template)
node tools/round-check/web.mjs <url>             # rounded corners measured at every display scale (rounded.md; measure.mjs for screenshots, godot/ for Godot)
tools/quiet-time.sh run <name> -- <command>         # a timing test in quiet time: other heavy work pauses, exit 77 = skipped, machine too busy
python3 tools/check-quiet-copies.py               # the projects' copies of quiet-time.sh and .cjs match (--write <repo> updates)
python3 tools/space-build.py --check             # verify the macOS build image
python3 tools/todo list <Repo>                   # TaskMind tickets (read; add/done only when asked for that ticket change)
python3 tools/taskmind tasks [Project]           # TaskMind projects/tasks: setup, add, done, status, comment (only when asked)
```

On macOS, run `space-build.py -- <command> [args...]` from a checkout on the build volume, a disk image attached at `~/Library/Developer/ClaudeDev`. It checks the backing image and cache paths, sets the temporary directory for that command, and its cache directories unless the image is on a shared drive, and disables the persistent Gradle daemon. The project’s build lane still takes its usual lock.

`tools/todo` reads `TODO_TOKEN` and `tools/taskmind` reads `TASKMIND_AGENT_TOKEN`, each with a token file as the fallback; `tools/taskmind` acts as the token's owner through the board's own permission checks, and `tools/taskmind --help` lists the commands and the outline format `setup` takes. `python3 -B tools/check.py` must pass before a push.
