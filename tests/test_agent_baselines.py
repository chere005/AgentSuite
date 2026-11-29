import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("agent_baselines", Path(__file__).parents[1] / "tools/check-agent-baselines.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BaselineTests(unittest.TestCase):
    def test_repairs_nested_and_worktree_files_without_changing_project_rules(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AgentSuite/AGENTS.md"
            baseline.parent.mkdir()
            baseline.write_text("Shared rules\n")
            files = [root / "App/AGENTS.md", root / "App/app/AGENTS.md", root / "worktrees/App/AGENTS.md"]
            for path in files:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("@../AgentSuite/AGENTS.md\n\n# Local rules\nKeep existing work.\n")
            paths, changes = MODULE.check(root, baseline, write=True)
            self.assertEqual(len(paths), 5)
            self.assertEqual(len(changes), 5)
            self.assertEqual(baseline.read_text(), "Shared rules\n")
            for path in files:
                self.assertIn(MODULE.IMPORT, path.read_text())
                self.assertTrue(path.read_text().endswith("# Local rules\nKeep existing work.\n"))
            self.assertEqual(MODULE.check(root, baseline)[1], [])
            self.assertIn("@AGENTS.md", (root / "CLAUDE.md").read_text())

    def test_leaves_vendored_skills_and_dependency_files_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AgentSuite/AGENTS.md"
            baseline.parent.mkdir()
            baseline.write_text("Shared rules\n")
            for relative in ["AgentSuite/skills/vendor/AGENTS.md", "App/.agents/skills/vendor/AGENTS.md",
                             "App/node_modules/dependency/AGENTS.md", "App/.agentteam/vendor-sources/upstream/AGENTS.md",
                             "App/.claude/worktrees/session/AGENTS.md"]:
                path = root / relative
                path.parent.mkdir(parents=True)
                path.write_text("Upstream instructions\n")
            MODULE.check(root, baseline, write=True)
            for path in root.rglob("AGENTS.md"):
                if path not in [baseline, root / "AGENTS.md"]:
                    self.assertEqual(path.read_text(), "Upstream instructions\n")

    def test_rejects_broken_managed_markers(self):
        for text in [MODULE.BEGIN, MODULE.END, MODULE.END + MODULE.BEGIN]:
            with self.assertRaises(ValueError):
                MODULE.referenced(text)

    def test_never_imports_the_baseline_into_itself(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AGENTS.md"
            baseline.write_text("Shared rules\n")
            self.assertEqual(MODULE.check(root, baseline, write=True), ([], []))
            self.assertEqual(baseline.read_text(), "Shared rules\n")

    def test_repairs_claude_import_without_losing_claude_rules(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AgentSuite/AGENTS.md"
            baseline.parent.mkdir()
            baseline.write_text("Shared rules\n")
            project = root / "App"
            project.mkdir()
            (project / "AGENTS.md").write_text("Local rules\n")
            (project / "CLAUDE.md").write_text("Existing Claude rules\n")
            MODULE.check(root, baseline, write=True)
            self.assertEqual((project / "CLAUDE.md").read_text(), "@AGENTS.md\n\nExisting Claude rules\n")
