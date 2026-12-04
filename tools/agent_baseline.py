"""Validate the shared baseline and render its import for installation and repair."""
import os
from pathlib import Path
import subprocess

BEGIN = "<!-- AgentSuite:reference:begin -->"
END = "<!-- AgentSuite:reference:end -->"
LEGACY_BEGIN = "<!-- AgentSuite:begin -->"
LEGACY_END = "<!-- AgentSuite:end -->"
DEFAULT_BASELINE = Path.home() / "GIT/AgentSuite/AGENTS.md"
DEFAULT_IMPORT = "~/GIT/AgentSuite/AGENTS.md"


def shared_baseline(source):
    """Use the main checkout's baseline even when invoked from a linked worktree."""
    source = source.resolve()
    if (source / ".git").is_file():
        result = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, check=True,
        )
        common = (source / result.stdout.strip()).resolve()
        baseline = common.parent / "AGENTS.md"
        if common.name == ".git" and baseline.is_file():
            return baseline
    return source / "AGENTS.md"


def reference_block(directory, baseline):
    try:
        path = Path(os.path.relpath(baseline, directory)).as_posix()
    except ValueError:  # Windows paths on different drives cannot be relative.
        path = baseline.as_posix()
    if baseline.resolve() == DEFAULT_BASELINE.resolve():
        path = DEFAULT_IMPORT
    return "\n".join([
        BEGIN,
        f"Read and follow the shared baseline at `{path}` before working here.",
        "If the checkout is elsewhere, locate `AgentSuite/AGENTS.md` beside this repository's main checkout.",
        "The shared `dtp` and `tdtp` definitions, authorization, and installed result apply in every project and worktree; local lane details do not redefine them.",
        f"@{path}",
        END,
    ])


def is_baseline_import(line, directory, baseline):
    raw = line.strip()
    if not raw.startswith("@"):
        return False
    target = raw[1:].replace("\\", "/")
    path = Path(target)
    if path.name != "AGENTS.md" or target in ("AGENTS.md", "./AGENTS.md"):
        return False
    prefix = path.parts[:-2]
    if target == DEFAULT_IMPORT or (path.parts[-2:] == ("AgentSuite", "AGENTS.md")
                                    and prefix and all(part == ".." for part in prefix)):
        return True  # Older sibling imports may point at a checkout that has moved.
    if target.startswith("~/"):
        path = path.expanduser()
    return (directory / path).resolve() == baseline.resolve()


def managed_blocks(text):
    blocks = []
    for begin, end in [(BEGIN, END), (LEGACY_BEGIN, LEGACY_END)]:
        if text.count(begin) != text.count(end) or text.count(begin) > 1:
            raise ValueError("Incomplete or duplicate AgentSuite markers")
        if begin in text:
            start, stop = text.index(begin), text.index(end)
            if stop < start:
                raise ValueError("Reversed AgentSuite markers")
            blocks.append((start, stop + len(end)))
    blocks.sort()
    if len(blocks) == 2 and blocks[1][0] < blocks[0][1]:
        raise ValueError("Overlapping AgentSuite markers")
    return blocks


def referenced(text, directory, baseline):
    for start, stop in reversed(managed_blocks(text)):
        text = text[:start] + text[stop:]
    local = "".join(line for line in text.splitlines(keepends=True)
                    if not is_baseline_import(line, directory, baseline))
    return reference_block(directory, baseline) + "\n\n" + local.lstrip("\n")


def claude_reference(text, directory, baseline):
    lines = []
    has_local_import = False
    for line in text.splitlines(keepends=True):
        if line.strip() == "@AGENTS.md":
            if has_local_import:
                continue
            has_local_import = True
        elif is_baseline_import(line, directory, baseline):
            continue
        lines.append(line)
    local = "".join(lines)
    return local if has_local_import else "@AGENTS.md\n\n" + local.lstrip("\n")


def validate_guidance(root):
    baseline = root / "AGENTS.md"
    rules = baseline.read_text(encoding="utf-8")
    claude = root / "CLAUDE.md"
    imports = claude.read_text(encoding="utf-8")
    errors = []
    try:
        if managed_blocks(rules):
            errors.append(f"{baseline}: the canonical baseline cannot contain an installer block")
    except ValueError as error:
        errors.append(f"{baseline}: {error}")
    if claude_reference(imports, root, baseline) != imports:
        errors.append(f"{claude}: import AGENTS.md once")
    seen = set()
    in_rule = False
    for number, line in enumerate(rules.splitlines(), 1):
        if line.startswith("- "):
            rule = line.strip()
            if rule in seen:
                errors.append(f"{baseline}:{number}: duplicate rule")
            seen.add(rule)
            in_rule = True
        elif not line.strip() or line.startswith("#"):
            in_rule = False
        elif in_rule:
            errors.append(f"{baseline}:{number}: keep each rule on one line")
    return errors
