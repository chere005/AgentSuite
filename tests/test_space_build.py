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


class SpaceBuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.drive = self.root / "SPACE"
        self.image = self.drive / "build-assets/SpaceDevelopment.sparsebundle"
        self.image.mkdir(parents=True)
        self.build = self.root / "Build Area"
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

        self.areas = [(self.drive, "build-assets/SpaceDevelopment.sparsebundle", self.build)]
        mock(space, "AREAS", new=self.areas)
        self.mount_set = {self.drive}
        mock(Path, "is_mount", autospec=True, side_effect=lambda path: path in self.mount_set)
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

    def test_mount_and_probe_failures_stop_before_writing(self):
        self.mount_set.clear()
        self.rejected()
        self.probe.assert_not_called()
        self.mount_set.add(self.drive)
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

    def test_command_rejects_a_sibling_with_the_same_prefix(self):
        outside = self.root / "Build Area copy"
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

    def test_requires_explicit_command_separator(self):
        for args in ([], ["--"], ["build"], ["--check", "--", "build"]):
            self.assertEqual(space.main(args), 2)
        self.probe.assert_not_called()
        self.execute.assert_not_called()


class FallbackTests(SpaceBuildTests):
    def setUp(self):
        super().setUp()
        self.backup_drive = self.root / "Big Music"
        self.backup_image = self.backup_drive / "ClaudeDev/ClaudeDev.sparsebundle"
        self.backup_image.mkdir(parents=True)
        self.backup_build = self.root / "ClaudeDev"
        self.backup_build.mkdir()
        self.areas.append((self.backup_drive, "ClaudeDev/ClaudeDev.sparsebundle", self.backup_build))
        self.volumes = {str(self.build): self.volume, str(self.backup_build): {
            "DeviceNode": "/dev/disk8s1", "MountPoint": str(self.backup_build), "Writable": True, "FilesystemType": "apfs"}}
        self.attachments = [self.attachment, {"image-path": str(self.backup_image), "system-entities": [
            {"dev-entry": "/dev/disk8s1", "mount-point": str(self.backup_build)}]}]

    def plist(self, command, **kwargs):
        if command[:3] == ("/usr/sbin/diskutil", "info", "-plist"):
            return plistlib.dumps(self.volumes[command[3]])
        return plistlib.dumps({"images": self.attachments})

    def mounts(self, *roots):
        self.mount_set.clear()
        self.mount_set.update(roots)

    def test_uses_big_music_when_space_is_absent(self):
        self.mounts(self.backup_drive)
        self.cwd.return_value = self.root
        self.assertEqual(space.main(["--check"]), 0)
        self.assertEqual(space.BUILD, self.backup_build)

    def test_prefers_space_when_both_are_mounted(self):
        self.mounts(self.drive, self.backup_drive)
        self.cwd.return_value = self.root
        self.assertEqual(space.main(["--check"]), 0)
        self.assertEqual(space.BUILD, self.build)

    def test_a_worktree_on_big_music_stays_on_big_music_when_space_is_back(self):
        self.mounts(self.drive, self.backup_drive)
        worktree = self.backup_build / "worktree"
        worktree.mkdir()
        self.cwd.return_value = worktree
        self.assertEqual(space.main(["--", "build"]), 0)
        self.assertEqual(space.BUILD, self.backup_build)
        self.assertTrue((self.backup_build / "tmp").is_dir())

    def test_neither_drive_mounted_stops_before_writing(self):
        self.mounts()
        self.rejected()
        self.assertFalse((self.backup_build / "tmp").exists())
