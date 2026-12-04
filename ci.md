# Quiet CI

GitHub mails a run's outcome to whoever triggered it, and a timeout or missing runner is a cancellation that `continue-on-error` does not cover. So no person ever owns a run that does work:

1. **A person's run only hands off.** Every workflow has a `handoff` job (`if: github.triggering_actor != 'github-actions[bot]'`, ubuntu, about ten seconds) that re-dispatches the same workflow at the same ref with the same inputs using `GITHUB_TOKEN`. The new run belongs to `github-actions[bot]`, so its outcome mails nobody. Tag pushes, `gh workflow run`, preflight dispatches and re-runs all take this path.
2. **Real jobs run only in the bot's run:** `if: github.triggering_actor == 'github-actions[bot]'`, or `needs` such a job without an unguarded `always()`, `failure()` or `cancelled()`.
3. **Every job is `continue-on-error: true`**, literally. Scripts read job and step conclusions; a green run can hold failed jobs.
4. **Nothing is cancelled.** Never `cancel-in-progress: true` or `gh run cancel`. A handoff run gets its own concurrency group (`format('handoff-{0}', github.run_id)`).
5. **Triggers: `push`, `workflow_dispatch`, `workflow_call` only.** `schedule` mails the author and `pull_request` cannot hand off. Every workflow keeps `workflow_dispatch`.
6. **Every job has `timeout-minutes`.** Never `actions/upload-artifact` or `download-artifact` (the quota fills, then every run fails).
7. **Retry by dispatching**, `gh workflow run <file> --ref <ref> -f ...`, never `gh run rerun` (a re-run is yours, so bot-only jobs skip).

Release workflows retry themselves: when `publish` finds a platform missing it re-dispatches the same tag with `attempt=N+1`, up to three runs, and `prepare` builds only the missing platforms. A draft left after the third run is reported by the lanes (`tools/gh-bot.sh last-release` at the start of every lane run).

## Checking it

```sh
python3 ~/GIT/AgentSuite/tools/check-workflows.py .   # exit 1 lists every violation
git config core.hooksPath ../AgentSuite/githooks      # once per checkout: pre-push runs the check
python3 ~/GIT/AgentSuite/tools/check-workflows.py --check-hook .
```

The checker reads `.github/workflows/*.yml` (PyYAML or Ruby's YAML) and flags `gh run rerun` and `gh run cancel` in tracked scripts. The command above checks the working copy. The shared pre-push hook checks each outgoing branch or tag at the commit Git will push, then passes Git's input to the checkout's own pre-push hook if present.

`--check-hook` also checks Git's effective hook path for an executable `pre-push` in checkouts with workflows. A custom hook must run the shared checker.

## Finding the bot's run

```sh
gh api "repos/OWNER/REPO/actions/workflows/release.yml/runs?head_sha=$SHA" \
  --jq '.workflow_runs[] | select(.triggering_actor.login == "github-actions[bot]") | [.id, .head_branch, .status] | @tsv'
```

Each MindSuite app carries `<App>/tools/gh-bot.sh` (origin CalMind, kept identical by `tools/shared-files.json`): `run` finds a preflight's bot run, `release <tag>` follows a release to publication, `last-release` warns about an unpublished one. New pipelines start from the [make-deployment](skills/make-deployment/SKILL.md) templates.
