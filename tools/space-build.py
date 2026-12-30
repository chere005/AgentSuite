#!/usr/bin/env python3
"""Check the build image (on SPACE at the shared server, local elsewhere) or run a command from a worktree inside it."""

import os
from pathlib import Path
import plistlib
import subprocess
import sys

# (folder, image in it, mount point of its APFS volume), in order of preference.
AREAS = [
    (Path("/Volumes/SPACE/build-assets"), "Builds.sparsebundle", Path.home() / "Library/Developer/ClaudeDev"),
    (Path.home() / "Library/Developer", "ClaudeDev.sparsebundle", Path.home() / "Library/Developer/ClaudeDev"),
]
DRIVE, IMAGE, BUILD = AREAS[0]
SHARED = "Builds.sparsebundle"  # on SPACE: too slow for caches of small files, so those stay where the caller has them
DIRECTORIES = {
    "GRADLE_USER_HOME": "caches/gradle",
    "npm_config_cache": "caches/npm",
    "CP_CACHE_DIR": "caches/cocoapods",
    "TMPDIR": "tmp",
}
USAGE = "usage: space-build.py --check | -- command [args ...]"


def read_plist(*command):
    return plistlib.loads(subprocess.check_output(command, stderr=subprocess.DEVNULL))


def verify_volume():
    image = DRIVE / IMAGE
    if not image.exists() or image.resolve(strict=True) != image:
        raise ValueError(f"expected the build image {image}")
    volume = read_plist("/usr/sbin/diskutil", "info", "-plist", str(BUILD))
    device = volume.get("DeviceNode")
    if (not device or volume.get("MountPoint") != str(BUILD) or volume.get("FilesystemType") != "apfs"
            or volume.get("Writable") is not True or not os.access(BUILD, os.W_OK | os.X_OK)):
        raise ValueError(f"expected a writable APFS volume mounted at {BUILD}")
    attachments = read_plist("/usr/bin/hdiutil", "info", "-plist")
    if not any(
        entity.get("dev-entry") == device and entity.get("mount-point") == str(BUILD)
        for entry in attachments.get("images", []) if entry.get("image-path") == str(image)
        for entity in entry.get("system-entities", [])
    ):
        raise ValueError(f"{device} at {BUILD} does not match {image}")


def check_directories():
    # Check parents first, before creating anything or following a cache symlink.
    for path in [BUILD / "caches", *(BUILD / name for name in DIRECTORIES.values())]:
        if path.is_symlink() or (path.exists() and (
            not path.is_dir() or path.stat().st_dev != BUILD.stat().st_dev
            or not os.access(path, os.W_OK | os.X_OK)
        )):
            raise ValueError(f"unsafe or unwritable build directory {path}")


def session_environment():
    cwd = Path.cwd().resolve(strict=True)
    if not cwd.is_relative_to(BUILD) or cwd.stat().st_dev != BUILD.stat().st_dev:
        raise ValueError(f"start the command in a worktree under {BUILD}")
    env = os.environ.copy()
    for key, name in DIRECTORIES.items():
        if IMAGE == SHARED and key != "TMPDIR":
            continue
        path = BUILD / name
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        env[key] = str(path)
    env["GRADLE_OPTS"] = (env.get("GRADLE_OPTS", "") + " -Dorg.gradle.daemon=false").strip()
    # A Command Line Tools SDKROOT pairs that SDK's Swift with Xcode's swiftc and breaks Swift builds.
    if env.get("SDKROOT", "").startswith("/Library/Developer/CommandLineTools/"):
        del env["SDKROOT"]
    return env


def choose_area():
    """Use the area the command starts in; otherwise the first one that verifies."""
    global DRIVE, IMAGE, BUILD
    cwd = Path.cwd().resolve()
    ordered = sorted(AREAS, key=lambda area: not cwd.is_relative_to(area[2]))
    errors = []
    for DRIVE, IMAGE, BUILD in ordered:
        try:
            verify_volume()
            return
        except (OSError, ValueError, subprocess.CalledProcessError, plistlib.InvalidFileException) as error:
            errors.append(str(error))
    raise ValueError("; ".join(errors))


def main(args):
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if args != ["--check"] and (len(args) < 2 or args[0] != "--"):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        choose_area()
        check_directories()
        if args == ["--check"]:
            print(f"Verified writable build volume {DRIVE / IMAGE} at {BUILD}")
        else:
            command = args[1:]
            os.execvpe(command[0], command, session_environment())
    except (OSError, ValueError, subprocess.CalledProcessError, plistlib.InvalidFileException) as error:
        print(f"space-build: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
