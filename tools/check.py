#!/usr/bin/env python3
"""Run AgentSuite's offline validation. Requires Python 3.10+, Bash and Node.js."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def validate_codex_mirror(root):
    from agent_baseline import CODEX_BEGIN, CODEX_END, DEFAULT_BASELINE, codex_mirror

    # Only the primary local checkout owns the installed snapshot.
    if os.environ.get("CI") or root.resolve() != DEFAULT_BASELINE.parent.resolve() or not (root / ".git").is_dir():
        return []
    mirror = Path.home() / ".codex/AGENTS.md"
    if mirror.parent.is_symlink() or mirror.is_symlink() or not mirror.is_file():
        return []
    try:
        data = mirror.read_bytes()
        if CODEX_BEGIN.encode() not in data and CODEX_END.encode() not in data:
            return []
        expected = codex_mirror(data.decode("utf-8"), DEFAULT_BASELINE).encode()
    except (OSError, ValueError):
        return ["Cannot verify ~/.codex/AGENTS.md. Check file access and the AgentSuite mirror markers."]
    if data != expected:
        return ["Codex guidance is stale. Run python3 tools/install.py codex ~/.codex to refresh it."]
    return []


def validate_material(root):
    errors = []
    for skill in (root / "skills").glob("*/SKILL.md"):
        text = skill.read_text(encoding="utf-8")
        header = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
        if not header:
            errors.append(f"{skill}: missing frontmatter")
            continue
        # The maintained manifests deliberately use one-line name/description fields.
        values = dict(re.findall(r"^(name|description): (.+)$", header[1], re.M))
        if values.get("name") != skill.parent.name or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", values.get("name", "")):
            errors.append(f"{skill}: invalid name")
        if not values.get("description") or len(values["description"]) > 1024:
            errors.append(f"{skill}: missing or oversized description")
    # Vendored skills (a SOURCE.md beside SKILL.md) are upstream copies kept unchanged; their
    # code samples look like links, so only AgentSuite's own Markdown is link-checked.
    vendored = {skill.parent for skill in (root / "skills").glob("*/SOURCE.md")}
    for directory in sorted(vendored):
        license_file = directory / "LICENSE.txt"
        if not license_file.is_file() or not license_file.read_text(encoding="utf-8").strip():
            errors.append(f"{directory}: vendored skill is missing its license text")
    for path in root.rglob("*.md"):
        if ".git" in path.relative_to(root).parts or any(v in path.parents for v in vendored):
            continue
        text = path.read_text(encoding="utf-8")
        for raw in re.findall(r"\[[^\]\n]*\]\(([^)\n]+)\)", text):
            link = raw.strip().strip("<>").split("#", 1)[0]
            if not link or urlsplit(link).scheme:
                continue
            if not (path.parent / unquote(link)).exists():
                errors.append(f"{path}: broken reference {link}")
    return errors


def bash_executable():
    candidates = [os.environ.get("BASH_EXE"), shutil.which("bash")]
    if os.name == "nt":
        candidates = [os.environ.get("BASH_EXE"),
            str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"),
            shutil.which("bash")]
    return next((candidate for candidate in candidates if candidate and Path(candidate).is_file()), None)


def main():
    if sys.version_info < (3, 10):
        sys.exit(f"needs Python 3.10+ (this is {sys.version.split()[0]}); run it with a newer python3")
    from agent_baseline import validate_guidance

    errors = validate_guidance(ROOT) + validate_codex_mirror(ROOT) + validate_material(ROOT)
    bash = bash_executable()
    node = os.environ.get("NODE_EXE") or shutil.which("node")
    if not bash:
        errors.append("Bash is required; set BASH_EXE to its executable")
    if not node:
        errors.append("Node.js is required; set NODE_EXE to its executable")
    if errors:
        sys.exit("\n".join(errors))
    for script in ("skills/bootstrap/bootstrap.sh", "skills/make-deployment/templates/preflight.sh"):
        subprocess.run([bash, "--noprofile", "--norc", "-n", str(ROOT / script)], check=True)
    subprocess.run([node, str(ROOT / "tools/palette-vectors.test.mjs")], check=True)
    environment = {**os.environ, "BASH_EXE": bash, "NODE_EXE": node, "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=ROOT, env=environment)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
