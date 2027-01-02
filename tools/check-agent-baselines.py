#!/usr/bin/env python3
"""Check or repair references to the shared AgentSuite instructions."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from agent_baseline import PRIVATE, claude_reference, referenced, shared_baseline

EXCLUDED = {".git", "node_modules", "dist", "build", "vendor", "__pycache__", ".next", ".codex", ".claude", "vendor-sources"}


def instruction_files(root, baseline):
    found = set()
    checkout = (root / ".git").exists()
    if (root / "AGENTS.md").resolve() != baseline.resolve():
        found.add(root / "AGENTS.md")
    for directory, children, files in os.walk(root, followlinks=False):
        # Skill AGENTS files are upstream material, and .claude/worktrees are other sessions' checkouts.
        children[:] = sorted(name for name in children if name not in EXCLUDED and name != "skills"
                             and not (Path(directory) / name).is_symlink()
                             and not (checkout and (Path(directory) / name / ".git").exists()))
        if "AGENTS.md" in files:
            path = Path(directory) / "AGENTS.md"
            if not path.is_symlink() and path.resolve() != baseline.resolve():
                found.add(path)
    # The baseline imports its private companion, so the companion never gets a reference back.
    private = (baseline.parent.parent / PRIVATE).resolve()
    return sorted(path for path in found if not path.resolve().is_relative_to(private))


def check(root, baseline, write=False):
    if not baseline.is_file():
        raise ValueError(f"Shared baseline is missing: {baseline}")
    if not root.is_dir():
        raise ValueError(f"Check directory does not exist: {root}")
    if (root / ".git").is_file() and shared_baseline(root) == baseline.resolve():
        baseline = root / "AGENTS.md"
    changed = {}
    agents = instruction_files(root, baseline)
    paths = list(agents)
    for path in agents:
        claude = path.with_name("CLAUDE.md")
        if claude.exists() or path.parent == root or (path.parent / ".git").exists():
            paths.append(claude)
    paths = sorted(paths)
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"Refusing to replace a symlink: {path}")
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        normalize = referenced if path.name == "AGENTS.md" else claude_reference
        new = normalize(old, path.parent, baseline)
        if old != new:
            changed[path] = new
    if write:
        for path, new in changed.items():
            mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
            descriptor, temporary = tempfile.mkstemp(prefix=".agentsuite-reference-", dir=path.parent)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
                    stream.write(new)
                os.chmod(temporary, mode)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
    return paths, list(changed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="explicit checkout or directory to check")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    root = args.root.resolve()
    try:
        paths, changed = check(root, shared_baseline(source), args.write)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"check-agent-baselines: {error}\n")
    for path in changed:
        print(("Updated " if args.write else "Missing reference: ") + str(path))
    print(f"Checked {len(paths)} project instruction files; {len(changed)} "
          + ("updated." if args.write else "need updates."))
    return 0 if args.write or not changed else 1


if __name__ == "__main__":
    raise SystemExit(main())
