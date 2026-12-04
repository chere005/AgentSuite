#!/usr/bin/env python3
"""Install AgentSuite guidance or the optional Claude brevity hook."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile

from agent_baseline import claude_reference, codex_mirror, referenced, shared_baseline

SOURCE = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    descriptor, name = tempfile.mkstemp(prefix=".agentsuite-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def repository_plan(target):
    target = target.resolve()
    source_root = SOURCE.resolve()
    baseline = shared_baseline(source_root)
    if (source_root.is_relative_to(target) or baseline.is_relative_to(target)
            or shared_baseline(target) == baseline):
        raise ValueError("Choose a consumer checkout, not AgentSuite or its parent")
    if not baseline.is_file():
        raise ValueError(f"Shared baseline is missing: {baseline}")
    manifest = target / ".agentsuite/install.json"
    previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    if not isinstance(previous, dict) or not isinstance(previous.get("files", {}), dict):
        raise ValueError("Invalid AgentSuite install manifest")
    agents = target / "AGENTS.md"
    claude = target / "CLAUDE.md"
    for path in (agents, claude):
        if path.is_symlink():
            raise ValueError(f"Refusing to read or replace an instruction symlink: {path}")
    text = agents.read_text(encoding="utf-8") if agents.exists() else ""
    plan = {agents: referenced(text, target, baseline).encode()}
    text = claude.read_text(encoding="utf-8") if claude.exists() else ""
    plan[claude] = claude_reference(text, target, baseline).encode()
    owned = {}
    for source in sorted((SOURCE / "skills").rglob("*")):
        if not source.is_file() or source.name == "README.md" or "__pycache__" in source.parts:
            continue
        relative = source.relative_to(SOURCE / "skills")
        for directory in (".agents/skills", ".claude/skills"):
            destination = target / directory / relative
            key, data = destination.relative_to(target).as_posix(), source.read_bytes()
            if destination.is_symlink() or any(parent.is_symlink() for parent in destination.parents if parent != target):
                raise ValueError(f"Refusing to write through a skill symlink: {destination}")
            if destination.exists():
                current = destination.read_bytes()
                if current != data and digest(current) != previous.get("files", {}).get(key):
                    raise ValueError(f"Locally modified or unowned skill: {destination}")
            plan[destination] = data
            owned[key] = digest(data)
    plan[manifest] = (json.dumps({"version": 1, "files": owned}, indent=2, sort_keys=True) + "\n").encode()
    retired = [name for name in previous.get("files", {}) if name not in owned and (target / name).exists()]
    if retired:
        raise ValueError("Retired managed skill files; review and remove explicitly: " + ", ".join(retired))
    return plan


def codex_plan(directory):
    baseline = shared_baseline(SOURCE)
    if directory.is_symlink():
        raise ValueError(f"Refusing to write through an instruction symlink: {directory}")
    path = directory.resolve() / "AGENTS.md"
    if path.is_symlink():
        raise ValueError(f"Refusing to replace an instruction symlink: {path}")
    if any((parent / ".git").exists() for parent in path.parents) or path == baseline.resolve():
        raise ValueError("Choose a Codex configuration directory outside a checkout")
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    return {path: codex_mirror(old, baseline).encode()}


def hook_plan(directory):
    directory = directory.resolve()
    settings = directory / "settings.json"
    text = settings.read_text(encoding="utf-8") if settings.exists() else "{}"
    document = json.loads(text)
    if not isinstance(document, dict):
        raise ValueError("Claude settings must be a JSON object")
    hooks = document.setdefault("hooks", {})
    if not isinstance(hooks, dict) or not isinstance(hooks.get("Stop", []), list):
        raise ValueError("Claude hooks.Stop must be a list")
    script = directory / "hooks/brevity.py"
    executable, filename = Path(sys.executable).as_posix(), script.as_posix()
    command = (f'"{executable}" "{filename}"' if os.name == "nt"
        else shlex.join([executable, filename]))
    groups = []
    for group in hooks.get("Stop", []):
        if not isinstance(group, dict) or not isinstance(group.get("hooks", []), list):
            raise ValueError("Invalid Claude Stop hook group")
        remaining = []
        for handler in group.get("hooks", []):
            if not isinstance(handler, dict):
                raise ValueError("Invalid Claude Stop hook handler")
            existing = handler.get("command", "")
            if not isinstance(existing, str):
                raise ValueError("Claude hook command must be a string")
            existing = existing.replace("\\", "/")
            if "hooks/brevity.py" not in existing:
                remaining.append(handler)
        if remaining:
            groups.append({**group, "hooks": remaining})
    groups.append({"hooks": [{"type": "command", "command": command}]})
    hooks["Stop"] = groups
    return {script: (SOURCE / "hooks/brevity.py").read_bytes(),
        settings: (json.dumps(document, indent=2) + "\n").encode()}


def apply(plan, *, check=False, dry_run=False):
    for path in plan:
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
            raise ValueError(f"Refusing to replace or write through a symlink: {path}")
    changes = [path for path, data in plan.items() if not path.exists() or path.read_bytes() != data]
    if check and changes:
        raise ValueError("Missing or stale: " + ", ".join(str(path) for path in changes))
    for path in changes:
        if not dry_run and not check:
            atomic_write(path, plan[path])
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    plans = {"repo": repository_plan, "hook": hook_plan, "codex": codex_plan}
    parser.add_argument("kind", choices=plans)
    parser.add_argument("path", type=Path)
    parser.add_argument("--check", action="store_true", help="Read-only verification")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        plan = plans[args.kind](args.path)
        changes = apply(plan, check=args.check, dry_run=args.dry_run)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"install: {error}\n")
    print(f"{'Would update' if args.dry_run else 'Checked' if args.check else 'Updated'} {len(changes)} files")


if __name__ == "__main__":
    main()
