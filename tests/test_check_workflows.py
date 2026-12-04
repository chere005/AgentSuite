import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_workflows", ROOT / "tools/check-workflows.py")
cw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cw)

HANDOFF = """
  handoff:
    if: github.triggering_actor != 'github-actions[bot]'
    runs-on: ubuntu-latest
    timeout-minutes: 5
    continue-on-error: true
    permissions:
      actions: write
    steps:
      - run: gh workflow run x.yml --ref "$GITHUB_REF_NAME"
"""

GOOD = """
name: Release
on:
  push:
    tags: ["v*"]
  workflow_dispatch:
concurrency:
  group: ${{ github.triggering_actor != 'github-actions[bot]' && format('handoff-{0}', github.run_id) || 'release' }}
  cancel-in-progress: false
jobs:""" + HANDOFF + """
  prepare:
    if: github.triggering_actor == 'github-actions[bot]'
    runs-on: ubuntu-latest
    timeout-minutes: 10
    continue-on-error: true
    steps: [{run: "true"}]
  build:
    needs: prepare
    if: needs.prepare.outputs.need == 'true'
    runs-on: macos-15
    timeout-minutes: 60
    continue-on-error: true
    steps: [{run: "true"}]
  publish:
    needs: [prepare, build]
    if: ${{ always() && github.triggering_actor == 'github-actions[bot]' }}
    runs-on: ubuntu-latest
    timeout-minutes: 10
    continue-on-error: true
    steps: [{run: "true"}]
"""


class CheckWorkflowsTests(unittest.TestCase):
    def check(self, workflow, scripts=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".github/workflows").mkdir(parents=True)
            (root / ".github/workflows/w.yml").write_text(textwrap.dedent(workflow), encoding="utf-8")
            for name, text in (scripts or {}).items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
            errors, _ = cw.check_repo(root)
            return "\n".join(errors)

    def test_compliant_workflow_passes(self):
        self.assertEqual(self.check(GOOD), "")

    def test_hook_audit_resolves_active_git_config_and_skips_empty_checkouts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            git = ["git", "-C", str(root)]
            subprocess.run([*git, "init", "--quiet", "--template="], check=True, env=env)
            command = [sys.executable, str(ROOT / "tools/check-workflows.py"), "--check-hook", str(root)]
            unchecked = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertEqual(unchecked.returncode, 0, unchecked.stdout + unchecked.stderr)

            flow = root / ".github/workflows/fixture.yml"
            flow.parent.mkdir(parents=True)
            flow.write_text(textwrap.dedent(GOOD), encoding="utf-8")
            missing = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
            self.assertIn("pre-push hook is missing or not executable", missing.stdout)

            hook = root / "config with spaces/pre-push"
            hook.parent.mkdir()
            hook.write_text("#!/bin/sh\nexit 64\n", encoding="utf-8")
            hook.chmod(0o755)
            subprocess.run([*git, "config", "core.hooksPath", hook.parent.name], check=True, env=env)
            configured = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertEqual(configured.returncode, 0, configured.stdout + configured.stderr)

    def test_job_without_continue_on_error(self):
        self.assertIn("job build: needs `continue-on-error: true`",
            self.check(GOOD.replace("timeout-minutes: 60\n    continue-on-error: true", "timeout-minutes: 60")))

    def test_preflight_only_continue_on_error_is_not_enough(self):
        out = self.check(GOOD.replace("timeout-minutes: 60\n    continue-on-error: true",
            "timeout-minutes: 60\n    continue-on-error: ${{ inputs.preflight == true }}"))
        self.assertIn("job build: needs `continue-on-error: true`", out)

    def test_missing_handoff(self):
        self.assertIn("has no `handoff` job", self.check(GOOD.replace("  handoff:", "  handoff_gone:")))

    def test_cancel_in_progress(self):
        self.assertIn("cancel-in-progress: true", self.check(GOOD.replace("cancel-in-progress: false", "cancel-in-progress: true")))

    def test_schedule_and_pull_request(self):
        out = self.check(GOOD.replace("  workflow_dispatch:", "  workflow_dispatch:\n  schedule:\n    - cron: '0 0 * * *'\n  pull_request:"))
        self.assertIn("triggers pull_request, schedule", out)

    def test_always_without_bot_check(self):
        out = self.check(GOOD.replace("if: ${{ always() && github.triggering_actor == 'github-actions[bot]' }}", "if: always()"))
        self.assertIn("job publish: uses always()", out)

    def test_root_job_without_bot_check(self):
        out = self.check(GOOD.replace("  prepare:\n    if: github.triggering_actor == 'github-actions[bot]'\n", "  prepare:\n"))
        self.assertIn("job prepare: must run only in the bot's run", out)

    def test_actor_guards_cannot_be_bypassed_or_negated(self):
        for job, comparison, error in [
            ("prepare", "==", "job prepare: must run only in the bot's run"),
            ("handoff", "!=", "job handoff: if must be github.triggering_actor"),
        ]:
            guard = f"github.triggering_actor {comparison} 'github-actions[bot]'"
            for condition in [f"{guard} || true", f"always() && ({guard} || true)", f"!({guard})"]:
                with self.subTest(job=job, condition=condition):
                    workflow = GOOD.replace(f"    if: {guard}\n", f"    if: ${{{{ {condition} }}}}\n")
                    self.assertIn(error, self.check(workflow))

    def test_actor_guards_can_be_required_among_other_conditions(self):
        workflow = GOOD.replace(
            "always() && github.triggering_actor == 'github-actions[bot]'",
            "(always() && ((github.triggering_actor == 'github-actions[bot]')) && "
            "(inputs.note == 'it''s just || text' || inputs.preflight))",
        )
        self.assertEqual(self.check(workflow), "")

    def test_real_jobs_only_inherit_from_a_bot_only_dependency(self):
        workflow = GOOD.replace(
            "  publish:",
            "  verify:\n    needs: [handoff, build]\n    runs-on: ubuntu-latest\n"
            "    timeout-minutes: 5\n    continue-on-error: true\n    steps: [{run: 'true'}]\n  publish:",
        )
        self.assertEqual(self.check(workflow), "")

        workflow = workflow.replace("    needs: prepare\n    if: needs.prepare.outputs.need == 'true'", "    needs: handoff")
        errors = self.check(workflow)
        self.assertIn("job build: must run only in the bot's run", errors)
        self.assertIn("job verify: must run only in the bot's run", errors)

    def test_an_explicit_success_check_must_also_be_required(self):
        workflow = GOOD.replace("if: needs.prepare.outputs.need == 'true'", "if: success() && always()")
        self.assertEqual(self.check(workflow), "")
        errors = self.check(workflow.replace("success() && always()", "${{ !success() }}"))
        self.assertIn("job build: uses success()", errors)

    def test_needs_workflow_dispatch(self):
        self.assertIn("no workflow_dispatch trigger", self.check(GOOD.replace("  workflow_dispatch:\n", "")))

    def test_handoff_group_shared_with_bot(self):
        out = self.check(GOOD.replace("${{ github.triggering_actor != 'github-actions[bot]' && format('handoff-{0}', github.run_id) || 'release' }}", "release"))
        self.assertIn("concurrency group does not depend on github.triggering_actor", out)

    def test_artifact_upload(self):
        out = self.check(GOOD.replace('steps: [{run: "true"}]\n  publish:', 'steps:\n      - uses: actions/upload-artifact@v4\n  publish:'))
        self.assertIn("upload-artifact", out)

    def test_invalid_yaml(self):
        self.assertIn("is not valid YAML", self.check("on: [push\njobs: {"))

    def test_gh_run_rerun_in_a_script(self):
        out = self.check(GOOD, {"tools/lane.sh": "echo retry\ngh run rerun 123 --failed\n"})
        self.assertIn("tools/lane.sh:2: `gh run rerun`", out)

    def test_gh_run_cancel_in_a_script(self):
        out = self.check(GOOD, {"scripts/preflight.sh": "gh run cancel \"$run\"\n"})
        self.assertIn("scripts/preflight.sh:1: `gh run cancel`", out)

    def test_extensionless_script_is_checked_on_every_os(self):
        # Needs no YAML parser. On Windows str(rel) is tools\lane, which once skipped every extensionless script.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tools").mkdir()
            (root / "tools/lane").write_text("#!/bin/sh\ngh run cancel 1\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
            out = "\n".join(cw.check_scripts(root))
        self.assertIn("tools/lane:2: `gh run cancel`", out)

    def test_this_repository_complies(self):
        errors, count = cw.check_repo(ROOT)
        self.assertEqual(errors, [])
        self.assertGreaterEqual(count, 1)


class PrePushTests(unittest.TestCase):
    def setUp(self):
        self.shell = os.environ.get("BASH_EXE") or shutil.which("bash")
        if not self.shell:
            self.skipTest("Bash is needed to run the Git hook")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("init", "--quiet", "--template=")
        self.workflow = self.root / ".github/workflows/w.yml"
        self.workflow.parent.mkdir(parents=True)

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=self.root, env=self.env, check=True, text=True, capture_output=True,
        ).stdout.strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "Fixture")
        return self.git("rev-parse", "HEAD")

    def pre_push(self, updates):
        return subprocess.run(
            [self.shell, str(ROOT / "githooks/pre-push"), "fixture", "unused"],
            cwd=self.root, env=self.env, input=updates, text=True, capture_output=True, timeout=30,
        )

    def test_checks_committed_workflow_and_script_even_when_working_copies_have_been_fixed(self):
        self.workflow.write_text(GOOD.replace("  workflow_dispatch:", "  workflow_dispatch:\n  pull_request:"), encoding="utf-8")
        script = self.root / "lane.sh"
        script.write_text("gh run rerun 123\n", encoding="utf-8")
        sha = self.commit()
        self.workflow.write_text(GOOD, encoding="utf-8")
        script.write_text("true\n", encoding="utf-8")
        self.git("add", "-A")

        result = self.pre_push(f"refs/heads/topic {sha} refs/heads/main {'0' * len(sha)}\n")

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("refs/heads/main", result.stdout)
        self.assertIn(".github/workflows/w.yml: triggers pull_request", result.stdout)
        self.assertIn("lane.sh:1: `gh run rerun`", result.stdout)

    def test_annotated_tag_uses_its_own_tree_and_local_hook_receives_original_input(self):
        self.workflow.write_text(GOOD, encoding="utf-8")
        sha = self.commit()
        self.git("tag", "-a", "v1.0.0", "-m", "Fixture")
        tag = self.git("rev-parse", "refs/tags/v1.0.0")
        self.workflow.write_text(GOOD.replace("  workflow_dispatch:", "  workflow_dispatch:\n  pull_request:"), encoding="utf-8")
        self.commit()
        hook = self.root / ".git/hooks/pre-push"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(b"#!/bin/sh\nprintf '%s\\n' \"$@\" > received-args\ncat > received-input\nexit 3\n")
        hook.chmod(0o755)
        null_sha = "0" * len(sha)
        updates = (f"refs/tags/v1.0.0 {tag} refs/tags/v1.0.0 {null_sha}\n"
                   f"(delete) {null_sha} refs/heads/obsolete {sha}\n")

        result = self.pre_push(updates)

        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("refs/tags/v1.0.0", result.stdout)
        self.assertEqual((self.root / "received-input").read_text(encoding="utf-8"), updates)
        self.assertEqual((self.root / "received-args").read_text(encoding="utf-8"), "fixture\nunused\n")


if __name__ == "__main__":
    unittest.main()
