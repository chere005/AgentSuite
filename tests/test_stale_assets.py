import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("stale_assets", ROOT / "tools/stale-assets.py")
assets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assets)


class StaleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def project(self, name, hours_old, *tracked):
        path = self.root / name
        (path / "node_modules").mkdir(parents=True)
        (path / "node_modules/fresh.js").write_text("generated")
        (path / ".gitignore").write_text("node_modules/\ndist/\n")
        stamp = time.time() - hours_old * 3600
        for file in ("main.js", ".gitignore", *tracked):
            source = path / file
            source.parent.mkdir(exist_ok=True)
            if not source.exists():
                source.write_text("source")
            os.utime(source, (stamp, stamp))
        date = f"{int(stamp)} +0000"
        env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        for command in (["init", "-q"], ["add", "main.js", ".gitignore", *tracked],
                        ["-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "core.hooksPath=none",
                         "-c", "commit.gpgsign=false", "commit", "-qm", "old"]):
            subprocess.run(["git", "-C", str(path), *command], check=True, env=env)
        self.age(path / ".git", stamp)
        return path

    def age(self, folder, stamp):
        for name in ("index", "HEAD", "logs/HEAD"):
            os.utime(folder / name, (stamp, stamp))

    def test_only_idle_projects_are_listed_and_nothing_is_removed(self):
        idle = self.project("idle", 48)
        active = self.project("active", 1)
        self.assertEqual(assets.stale([self.root]), [(idle, [idle / "node_modules"])])
        self.assertTrue((idle / "node_modules/fresh.js").exists())
        self.assertTrue((active / "node_modules").exists())

    def test_work_in_a_linked_worktree_keeps_the_project_active(self):
        path = self.project("main", 48)
        other = self.root.parent / (self.root.name + "-worktree")
        self.addCleanup(lambda: __import__("shutil").rmtree(other, ignore_errors=True))
        subprocess.run(["git", "-C", str(path), "worktree", "add", "-q", "-b", "work", str(other)], check=True)
        self.assertEqual(assets.stale([self.root]), [])

    def test_tracked_and_unignored_folders_are_never_listed(self):
        path = self.project("work", 48, "build/icon.png")
        new = path / "target"
        new.mkdir()
        (new / "notes.txt").write_text("not ignored")
        self.assertEqual(assets.stale([self.root]), [(path, [path / "node_modules"])])

    def test_a_checkout_a_service_starts_from_is_never_listed(self):
        hub = self.project("hub", 48)
        idle = self.project("idle", 48)
        for named in (hub, hub / ".venv/bin/python"):
            self.assertEqual(assets.stale([self.root], services=[named], opened=[]), [(idle, [idle / "node_modules"])])

    def test_a_folder_a_running_program_has_open_is_never_listed(self):
        path = self.project("served", 48)
        (path / "dist").mkdir()
        (path / "dist/app.js").write_text("built")
        opened = [path / "node_modules/fresh.js"]
        self.assertEqual(assets.stale([self.root], services=[], opened=opened), [(path, [path / "dist"])])
        self.assertEqual(assets.stale([self.root], services=[], opened=[path / "main.js"]),
                         [(path, [path / "dist", path / "node_modules"])])

    def test_the_services_and_open_files_of_this_machine_are_read(self):
        self.assertIsInstance(assets.service_paths(), list)
        with open(__file__) as held:
            self.assertTrue(os.name == "nt" or assets.within(Path(held.name).parent, assets.open_paths()))

    def test_release_files_are_parked_not_purged(self):
        path = self.project("release", 48)
        (path / "dist").mkdir()
        (path / "dist/App-1.0.0.zip").write_text("signed")
        self.assertEqual(assets.action(path / "dist"), "park")
        self.assertEqual(assets.action(path / "node_modules"), "purge")


if __name__ == "__main__":
    unittest.main()
