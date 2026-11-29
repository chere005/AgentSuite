# AgentSuite

The `AGENTS.md`, skills and tools shared by Sean's repos.

## Disclaimer

Feel free to copy the instructions, skills and tools into your own projects, etc.

**This is a personal project to have some fun with claude code, which generated essentially all of the code, and the rest of this readme:**

## Quick start / Install

```sh
python3 tools/install.py repo ../MindSuite   # --dry-run first, --check later
```

Writes a managed block into the repo's `AGENTS.md`, adds `@AGENTS.md` to its `CLAUDE.md`, and copies the skills to `.agents/skills` and `.claude/skills`.

## Platforms

- Any machine with Python 3.10+. Checks also need Bash and Node; CI runs them on Windows, macOS and Linux.

## Usage

```sh
python3 tools/install.py hook ~/.claude      # Claude Code hook that asks for shorter replies
python3 tools/todo list AgentSuite           # read this repo's tickets and lifecycle columns
python3 tools/todo status 123 doing -n "Working on the assigned fix"
python3 tools/todo done --task TASK_ID -n "Verified release evidence" # ID from the existing Development task's URL
python3 -B tools/check.py                    # offline checks
```

## Notes

- Five of our own skills (PHP web work, NearlyFreeSpeech hosting, machine bootstrap, GitHub Releases deployment, Electron) plus three vendored from Anthropic and Vercel. See [skills/](skills/README.md).
- The hook warns past six prose lines or 700 characters; `AGENTSUITE_BREVITY_MODE=block` refuses, `off` disables.
- `tools/todo` needs `TODO_TOKEN` or `~/.config/seancheren/todo-token`; `add` and `done` propose changes for approval, while `status` keeps existing tickets in To do, In Progress, On Hold or Done under Sean's standing authorization.
## Suite releases

- Release shorthand: **`tdtp`** = test, deploy, tag, push (full tests first); **`dtp`** = deploy, tag, push (only the tests the change needs). Both end with the new version installed on Sean's machine. Typing either authorizes that repo's release only.
- Those meanings apply in every project and worktree; the project's lane changes the procedure, not the meaning. See [the shared release rules](AGENTS.md#release-shorthand-in-every-project).
- Check all project instruction references with `python3 -B tools/check-agent-baselines.py`; repair missing or stale references and Claude's `@AGENTS.md` imports with `--write`. Local project rules and vendored skills are preserved.

## Building

Nothing to build. `python3 -B tools/check.py` validates the skills, lints `bootstrap.sh` and runs the unit tests.

## Documentation

- [AGENTS.md](AGENTS.md): the working agreements.
- [skills/README.md](skills/README.md): the skills.

## Contributing

Issues and pull requests are welcome. `python3 -B tools/check.py` must pass. No licence file yet.
