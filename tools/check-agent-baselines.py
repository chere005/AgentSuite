#!/usr/bin/env python3
"""Check or repair references to the shared AgentSuite instructions."""
import argparse
import os
from pathlib import Path
import tempfile

BEGIN = "<!-- AgentSuite:reference:begin -->"
END = "<!-- AgentSuite:reference:end -->"
IMPORT = "@~/GIT/AgentSuite/AGENTS.md"
BLOCK = "\n".join([
    BEGIN,
    "Read and follow the shared baseline at `~/GIT/AgentSuite/AGENTS.md` before working here.",
    "If the checkout is elsewhere, locate `AgentSuite/AGENTS.md` beside this repository's main checkout.",
    "The shared `dtp` and `tdtp` definitions, authorization, and installed result apply in every project and worktree; local lane details do not redefine them.",
    IMPORT,
    END,
])
EXCLUDED = {".git", "node_modules", "dist", "build", "vendor", "__pycache__", ".next", ".codex", ".claude", "vendor-sources"}


def instruction_files(root, baseline):
    found = set()
    if (root / "AGENTS.md").resolve() != baseline.resolve():
        found.add(root / "AGENTS.md")
    for directory, children, files in os.walk(root, followlinks=False):
        # Skill AGENTS files are upstream material, and .claude/worktrees are other sessions' checkouts.
        children[:] = sorted(name for name in children if name not in EXCLUDED and name != "skills"
                             and not (Path(directory) / name).is_symlink())
        if "AGENTS.md" in files:
            path = Path(directory) / "AGENTS.md"
            if not path.is_symlink() and path.resolve() != baseline.resolve():
                found.add(path)
    return sorted(found)


def referenced(text):
    if text.count(BEGIN) != text.count(END) or text.count(BEGIN) > 1:
        raise ValueError("Incomplete or duplicate AgentSuite reference markers")
    if BEGIN in text:
        start, finish = text.index(BEGIN), text.index(END)
        if finish < start:
            raise ValueError("Reversed AgentSuite reference markers")
        text = text[:start] + text[finish + len(END):]
    text = "".join(line for line in text.splitlines(keepends=True)
                   if not (line.strip().startswith("@") and "AgentSuite/AGENTS.md" in line))
    return BLOCK + "\n\n" + text.lstrip("\n")


def check(root, baseline, write=False):
    if not baseline.is_file():
        raise ValueError(f"Shared baseline is missing: {baseline}")
    changed = []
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
        new = referenced(old) if path.name == "AGENTS.md" else (
            old if "@AGENTS.md" in [line.strip() for line in old.splitlines()] else "@AGENTS.md\n\n" + old)
        if old == new:
            continue
        changed.append(path)
        if write:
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
    return paths, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    baseline = Path(__file__).resolve().parents[1] / "AGENTS.md"
    paths, changed = check(args.root.resolve(), baseline, args.write)
    for path in changed:
        print(("Updated " if args.write else "Missing reference: ") + str(path))
    print(f"Checked {len(paths)} project instruction files; {len(changed)} "
          + ("updated." if args.write else "need updates."))
    return 0 if args.write or not changed else 1


if __name__ == "__main__":
    raise SystemExit(main())
