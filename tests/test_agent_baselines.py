import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
SPEC = importlib.util.spec_from_file_location("check_agent_baselines", TOOLS / "check-agent-baselines.py")
CHECKER = importlib.util.module_from_spec(SPEC)
with patch.object(sys, "path", [str(TOOLS), *sys.path]):
    SPEC.loader.exec_module(CHECKER)
    import agent_baseline
    from check import validate_codex_mirror
    from agent_baseline import BEGIN, END, LEGACY_BEGIN, LEGACY_END, reference_block, referenced, validate_guidance


class BaselineTests(unittest.TestCase):
    def test_preflight_checks_only_the_primary_managed_mirror_without_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            root = home / "GIT/AgentSuite"
            baseline = root / "AGENTS.md"
            (root / ".git").mkdir(parents=True)
            baseline.write_text("First rule.\n", encoding="utf-8")
            mirror = home / ".codex/AGENTS.md"
            with patch.object(Path, "home", return_value=home), patch.dict(os.environ, {"CI": ""}), \
                    patch.object(agent_baseline, "DEFAULT_BASELINE", baseline):
                self.assertEqual(validate_codex_mirror(root), [])
                self.assertFalse(mirror.exists())
                mirror.parent.mkdir()
                local = "Local fixture text.\n"
                mirror.write_bytes(local.encode())
                self.assertEqual(validate_codex_mirror(root), [])
                installed = agent_baseline.codex_mirror(local, baseline).encode()
                mirror.write_bytes(installed)
                self.assertEqual(validate_codex_mirror(root), [])

                baseline.write_text("New rule.\n", encoding="utf-8")
                errors = "\n".join(validate_codex_mirror(root))
                self.assertIn("tools/install.py codex ~/.codex", errors)
                self.assertNotIn("Local fixture text", errors)
                self.assertEqual(mirror.read_bytes(), installed)
                with patch.dict(os.environ, {"CI": "true"}):
                    self.assertEqual(validate_codex_mirror(root), [])
                other = home / "other"
                (other / ".git").mkdir(parents=True)
                self.assertEqual(validate_codex_mirror(other), [])

                mirror.write_bytes((agent_baseline.CODEX_BEGIN + local).encode())
                self.assertIn("markers", "\n".join(validate_codex_mirror(root)))
                (root / ".git").rmdir()
                (root / ".git").write_text("gitdir: elsewhere\n")
                self.assertEqual(validate_codex_mirror(root), [])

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
            paths, changes = CHECKER.check(root, baseline, write=True)
            self.assertEqual(len(paths), 5)
            self.assertEqual(len(changes), 5)
            self.assertEqual(baseline.read_text(), "Shared rules\n")
            for path in files:
                self.assertTrue(path.read_text().startswith(reference_block(path.parent, baseline)))
                self.assertTrue(path.read_text().endswith("# Local rules\nKeep existing work.\n"))
            self.assertEqual(CHECKER.check(root, baseline)[1], [])
            self.assertIn("@AGENTS.md", (root / "CLAUDE.md").read_text())

    def test_leaves_vendored_skills_and_dependency_files_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AgentSuite/AGENTS.md"
            baseline.parent.mkdir()
            baseline.write_text("Shared rules\n")
            for relative in ["AgentSuite/skills/vendor/AGENTS.md", "App/.agents/skills/vendor/AGENTS.md",
                             "App/node_modules/dependency/AGENTS.md", "App/tools/vendor-sources/upstream/AGENTS.md",
                             "App/.claude/worktrees/session/AGENTS.md"]:
                path = root / relative
                path.parent.mkdir(parents=True)
                path.write_text("Upstream instructions\n")
            CHECKER.check(root, baseline, write=True)
            for path in root.rglob("AGENTS.md"):
                if path not in [baseline, root / "AGENTS.md"]:
                    self.assertEqual(path.read_text(), "Upstream instructions\n")

    def test_leaves_the_private_companion_alone(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AgentSuite/AGENTS.md"
            private = root / "AgentSuitePrivate/AGENTS.md"
            for path in (baseline, private):
                path.parent.mkdir()
                path.write_text("Rules\n")
            paths, _ = CHECKER.check(root, baseline, write=True)
            self.assertNotIn(private, paths)
            self.assertEqual(CHECKER.check(private.parent, baseline, write=True), ([], []))
            self.assertEqual(private.read_text(), "Rules\n")

    def test_the_baseline_loads_the_private_companion_once_and_the_codex_mirror_names_its_full_path(self):
        baseline = TOOLS.parent / "AGENTS.md"
        rules = baseline.read_text(encoding="utf-8")
        self.assertEqual(rules.splitlines().count("@../AgentSuitePrivate/AGENTS.md"), 1)
        mirror = agent_baseline.codex_rules(rules, "/home/me/AgentSuite")
        self.assertIn("`/home/me/AgentSuitePrivate/AGENTS.md`", mirror)
        self.assertNotIn("../AgentSuitePrivate", mirror)

    def test_rejects_broken_managed_markers(self):
        for text in [BEGIN, END, END + BEGIN, LEGACY_BEGIN, BEGIN + LEGACY_BEGIN + END + LEGACY_END]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                referenced(text, Path("."), Path("AgentSuite/AGENTS.md"))

    def test_never_imports_the_baseline_into_itself(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            baseline = root / "AGENTS.md"
            baseline.write_text("Shared rules\n")
            self.assertEqual(CHECKER.check(root, baseline, write=True), ([], []))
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
            CHECKER.check(root, baseline, write=True)
            self.assertEqual((project / "CLAUDE.md").read_text(), "@AGENTS.md\n\nExisting Claude rules\n")

    def test_checker_repairs_legacy_snapshot_without_touching_a_nested_checkout(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            baseline = home / "AgentSuite/AGENTS.md"
            baseline.parent.mkdir()
            baseline.write_text("Shared rule\n")
            consumer = home / "consumer"
            nested = consumer / "nested"
            nested.mkdir(parents=True)
            (consumer / ".git").mkdir()
            (nested / ".git").write_text("gitdir: elsewhere\n")
            (nested / "AGENTS.md").write_text("Other checkout rule\n")
            instructions = consumer / "AGENTS.md"
            block = reference_block(consumer, baseline)
            instructions.write_text(f"{block}\n\n{LEGACY_BEGIN}\nStale copy\n{LEGACY_END}\n\nLocal rule\n")
            self.assertIn(instructions, CHECKER.check(consumer, baseline)[1])
            CHECKER.check(consumer, baseline, write=True)
            self.assertEqual(instructions.read_text(), block + "\n\nLocal rule\n")
            self.assertEqual((nested / "AGENTS.md").read_text(), "Other checkout rule\n")
            self.assertEqual(CHECKER.check(consumer, baseline)[1], [])

    def test_checker_requires_an_explicit_directory(self):
        result = subprocess.run([sys.executable, "-B", str(TOOLS / "check-agent-baselines.py")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("required: root", result.stderr)

    def test_preflight_flags_duplicate_and_multiline_rules_and_imports(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "AGENTS.md").write_text("# Rules\n\n- First rule.\n- Second rule.\n")
            (root / "CLAUDE.md").write_text("# Claude\n\n@AGENTS.md\n")
            self.assertEqual(validate_guidance(root), [])
            (root / "AGENTS.md").write_text("# Rules\n\n- One rule\n  on two lines.\n- One rule\n")
            (root / "CLAUDE.md").write_text("@AGENTS.md\n@AGENTS.md\n")
            errors = "\n".join(validate_guidance(root))
            self.assertIn("keep each rule on one line", errors)
            self.assertIn("duplicate rule", errors)
            self.assertIn("import AGENTS.md once", errors)
