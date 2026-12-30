import importlib.util
from io import StringIO
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("space_build", ROOT / "tools/space-build.py")
space = importlib.util.module_from_spec(spec)
spec.loader.exec_module(space)


class AreaTests(unittest.TestCase):
    def test_space_first_then_the_local_image(self):
        build = Path.home() / "Library/Developer/ClaudeDev"
        self.assertEqual(space.AREAS, [
            (Path("/Volumes/SPACE/build-assets"), "Builds.sparsebundle", build),
            (Path.home() / "Library/Developer", "ClaudeDev.sparsebundle", build),
        ])


class SpaceBuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.drive = self.root / "Developer"
        self.image = self.drive / "ClaudeDev.sparsebundle"
        self.image.mkdir(parents=True)
        self.build = self.root / "ClaudeDev"
        self.worktree = self.build / "worktree"
        self.worktree.mkdir(parents=True)
        self.volume = {"DeviceNode": "/dev/disk7s1", "MountPoint": str(self.build),
                       "Writable": True, "FilesystemType": "apfs"}
        self.entity = {"dev-entry": "/dev/disk7s1", "mount-point": str(self.build)}
        self.attachment = {"image-path": str(self.image), "system-entities": [{}, self.entity]}

        def mock(target, attr, **options):
            context = patch.object(target, attr, **options)
            self.addCleanup(context.stop)
            return context.start()

        self.areas = [(self.drive, "ClaudeDev.sparsebundle", self.build)]
        mock(space, "AREAS", new=self.areas)
        self.cwd = mock(Path, "cwd", return_value=self.worktree)
        self.probe = mock(subprocess, "check_output", side_effect=self.plist)
        self.execute = mock(os, "execvpe")
        mock(space.sys, "stdout", new=StringIO())
        mock(space.sys, "stderr", new=StringIO())

    def plist(self, command, **kwargs):
        if command == ("/usr/sbin/diskutil", "info", "-plist", str(self.build)):
            return plistlib.dumps(self.volume)
        self.assertEqual(command, ("/usr/bin/hdiutil", "info", "-plist"))
        return plistlib.dumps({"images": [self.attachment]})

    def rejected(self):
        self.assertEqual(space.main(["--", "build"]), 1)
        self.execute.assert_not_called()
        self.assertFalse((self.build / "tmp").exists())

    def test_check_is_read_only_and_works_outside_the_volume(self):
        self.cwd.return_value = self.root
        self.assertEqual(space.main(["--check"]), 0)
        self.assertEqual(self.probe.call_count, 2)
        self.execute.assert_not_called()
        self.assertEqual(list(self.build.iterdir()), [self.worktree])

    def test_probe_failures_stop_before_writing(self):
        self.probe.side_effect = subprocess.CalledProcessError(1, "diskutil")
        self.rejected()

    def test_wrong_mount_device_filesystem_or_read_only(self):
        for key, value in [("MountPoint", "/"), ("DeviceNode", "/dev/disk9"),
                           ("FilesystemType", "exfat"), ("Writable", False)]:
            with self.subTest(key=key), patch.dict(self.volume, {key: value}):
                self.rejected()
        with patch.dict(self.attachment, {"image-path": str(self.image) + ".other"}):
            self.rejected()
        with patch.dict(self.entity, {"mount-point": str(self.root)}):
            self.rejected()

    def test_falls_back_to_the_second_image_on_the_same_mount_point(self):
        shared = self.root / "SPACE"
        self.areas.insert(0, (shared, "Builds.sparsebundle", self.build))
        self.assertEqual(space.main(["--check"]), 0)
        self.assertEqual(space.DRIVE / space.IMAGE, self.image)
        (shared / "Builds.sparsebundle").mkdir(parents=True)
        self.assertEqual(space.main(["--check"]), 0)
        self.assertEqual(space.DRIVE / space.IMAGE, self.image)
        self.attachment["image-path"] = str(shared / "Builds.sparsebundle")
        self.assertEqual(space.main(["--check"]), 0)
        self.assertEqual(space.DRIVE / space.IMAGE, shared / "Builds.sparsebundle")

    def test_command_rejects_a_sibling_with_the_same_prefix(self):
        outside = self.root / "ClaudeDev copy"
        outside.mkdir()
        self.cwd.return_value = outside
        self.rejected()
        self.assertFalse((self.build / "caches").exists())

    @unittest.skipIf(os.name == "nt", "Windows symlinks can require elevation")
    def test_no_writes_through_redirected_cache_parent_or_leaf(self):
        outside = self.root / "outside"
        outside.mkdir()
        for name in ("caches", "caches/cocoapods"):
            with self.subTest(name=name):
                link = self.build / name
                link.parent.mkdir(exist_ok=True)
                link.symlink_to(outside, target_is_directory=True)
                self.rejected()
                self.assertEqual(list(outside.iterdir()), [])
                self.assertFalse((self.build / "caches/gradle").exists())
                link.unlink()

    def test_command_preserves_arguments_and_only_sets_child_environment(self):
        inherited = {"GRADLE_OPTS": "-Xmx1g", "RUNNER_TEMP": "/tmp/runner", "MIND_HEAVY_LOCK": "/tmp/lock"}
        command = ["npm", "run", "build", "--", "with spaces", "$literal"]
        with patch.dict(os.environ, inherited, clear=True):
            self.assertEqual(space.main(["--", *command]), 0)
            self.assertEqual(dict(os.environ), inherited)
        expected = {**inherited, "GRADLE_OPTS": "-Xmx1g -Dorg.gradle.daemon=false"}
        for key, name in {"GRADLE_USER_HOME": "caches/gradle", "npm_config_cache": "caches/npm",
                          "CP_CACHE_DIR": "caches/cocoapods", "TMPDIR": "tmp"}.items():
            self.assertTrue((self.build / name).is_dir())
            expected[key] = str(self.build / name)
        self.execute.assert_called_once_with("npm", command, expected)

    def test_the_shared_image_leaves_the_callers_caches_alone(self):
        shared = self.drive / space.SHARED
        shared.mkdir()
        self.areas[:] = [(self.drive, space.SHARED, self.build)]
        self.attachment["image-path"] = str(shared)
        inherited = {"GRADLE_USER_HOME": "/own/gradle", "TMPDIR": "/own/tmp"}
        with patch.dict(os.environ, inherited, clear=True):
            self.assertEqual(space.main(["--", "npm", "ci"]), 0)
        env = self.execute.call_args.args[2]
        self.assertEqual(env["GRADLE_USER_HOME"], "/own/gradle")
        self.assertEqual(env["TMPDIR"], str(self.build / "tmp"))
        self.assertNotIn("npm_config_cache", env)
        self.assertFalse((self.build / "caches").exists())

    def test_requires_explicit_command_separator(self):
        for args in ([], ["--"], ["build"], ["--check", "--", "build"]):
            self.assertEqual(space.main(args), 2)
        self.probe.assert_not_called()
        self.execute.assert_not_called()


class MissingImageTests(SpaceBuildTests):
    def test_no_image_stops_before_writing(self):
        self.image.rmdir()
        self.rejected()
