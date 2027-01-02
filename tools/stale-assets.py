#!/usr/bin/env python3
"""List build output of projects nobody has touched in 24 hours. Read-only: it never deletes or moves.

"purge" marks what can be rebuilt; "park" marks folders holding release files, to move to shared storage.
A checkout that a service starts from, and a folder a running program has files open in, are in use however
old they are and are never listed: removing a live service's environment stops it at its next start.
"""

import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time

RELEASE = (".zip", ".dmg", ".pkg", ".exe", ".msi", ".apk", ".aab", ".ipa", ".appimage", ".tar", ".gz", ".zst")
GENERATED = {"node_modules", "dist", "build", "target", ".build", "DerivedData", "Pods", ".gradle", ".venv", ".godot"}


def walk(root):
    """(generated directories, newest modification of everything else) under root."""
    found, newest = [], 0.0
    for base, dirs, files in os.walk(root):
        for name in list(dirs):
            if name in GENERATED or name == ".git":
                dirs.remove(name)
                if name != ".git":
                    found.append(Path(base) / name)
        for name in files:
            if name != ".DS_Store":
                try:
                    newest = max(newest, os.lstat(os.path.join(base, name)).st_mtime)
                except OSError:
                    pass
    return sorted(found), max(newest, git_activity(root))


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)


def git_activity(root):
    """Newest commit on any branch, or checkout or staging here or in a linked worktree."""
    if not (Path(root) / ".git").exists():
        return 0.0
    commit = git(root, "log", "-1", "--all", "--format=%ct").stdout.strip()
    newest = float(commit or 0)
    common = git(root, "rev-parse", "--git-dir", "--git-common-dir").stdout.split()
    for folder in (Path(root) / name for name in common):
        for base in [folder, *folder.glob("worktrees/*")]:
            for name in ("HEAD", "index", "logs/HEAD"):
                if (base / name).is_file():
                    newest = max(newest, (base / name).stat().st_mtime)
    return newest


def disposable(path):
    """Only what Git ignores and tracks nothing inside: anything else may be someone's work."""
    ignored = git(path.parent, "check-ignore", "-q", path.name).returncode == 0
    return ignored and not git(path.parent, "ls-files", "--", path.name).stdout.strip()


def action(path):
    """Signed packages cannot be remade byte for byte, so a folder holding any is parked."""
    if path.name in ("dist", "build", "target"):
        for _, _, files in os.walk(path):
            if any(name.lower().endswith(RELEASE) or name.startswith("SHA256SUMS") for name in files):
                return "park"
    return "purge"


def size(path):
    total = 0
    for base, _, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
    return total / 1024 ** 3


def service_paths():
    """Where launchd jobs start and what they run (macOS): the folders and programs their property lists name."""
    paths = []
    if sys.platform != "darwin":
        return paths
    for folder in (Path.home() / "Library/LaunchAgents", Path("/Library/LaunchAgents"), Path("/Library/LaunchDaemons")):
        for file in sorted(folder.glob("*.plist")):
            try:
                job = plistlib.loads(file.read_bytes())
            except Exception:
                continue
            named = [job.get("WorkingDirectory"), job.get("Program"), *(job.get("ProgramArguments") or [])]
            paths += [Path(value) for value in named if isinstance(value, str) and value.startswith("/")]
    return paths


def open_paths():
    """Every file a running program has open or mapped, and the folder it runs in; none where lsof is missing."""
    try:
        listing = subprocess.run(["lsof", "-n", "-P", "-F", "n"], capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [Path(line[1:]) for line in listing.splitlines() if line.startswith("n/")]


def within(folder, paths):
    """Whether any of the paths is the folder or inside it, however either is spelled."""
    folder = folder.resolve()
    return any(path == folder or folder in path.parents for path in (Path(os.path.realpath(p)) for p in paths))


def stale(roots, hours=24, now=None, services=None, opened=None):
    """(project, [generated directories]) for each idle project that has any, in use left out."""
    cutoff = (now or time.time()) - hours * 3600
    result = []
    for root in roots:
        if not root.is_dir():
            continue
        for project in sorted(p for p in root.iterdir() if p.is_dir() and not p.is_symlink()):
            found, newest = walk(project)
            found = [path for path in found if disposable(path)]
            if not found or newest >= cutoff:
                continue
            services = service_paths() if services is None else services
            if within(project, services):
                continue
            opened = open_paths() if opened is None else opened
            found = [path for path in found if not within(path, opened)]
            if found:
                result.append((project, found))
    return result


def main(argv=None):
    home = Path.home()
    area = home / "Library/Developer/ClaudeDev"
    parser = argparse.ArgumentParser(description=__doc__)
    defaults = [home / "GIT", area / "worktrees"] + ([Path("C:/GIT")] if os.name == "nt" else [])
    parser.add_argument("roots", nargs="*", type=Path, default=defaults)
    parser.add_argument("--hours", type=float, default=24)
    args = parser.parse_args(argv)
    for project, found in stale(args.roots, args.hours):
        for path in found:
            print(f"{action(path):5} {size(path):8.2f} GB  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
