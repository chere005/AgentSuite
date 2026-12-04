#!/usr/bin/env python3
"""Check a repo's GitHub Actions workflows against the quiet-CI contract (AgentSuite/ci.md).

    python3 tools/check-workflows.py [REPO_DIR ...]      default: the current directory
    python3 tools/check-workflows.py --push REPO_DIR     read outgoing refs from Git's pre-push input

GitHub mails a run's outcome to whoever triggered it. The contract keeps every run a person (or a person's agent)
triggers down to one tiny `handoff` job that re-dispatches the workflow as the repository's bot (GITHUB_TOKEN); the
bot's run does the real work, and every job is continue-on-error so even the bot's run stays green. Our own scripts
read job results; GitHub has nothing to mail about.

Exit 0 = every workflow complies, 1 = violations (listed), 2 = could not check (no YAML parser, unreadable file).
Needs PyYAML, or Ruby's bundled YAML (macOS ships it). Python 3.8+.
"""
import argparse
import os
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

BOT = "github-actions[bot]"
BOT_RUN = re.compile(r"github\.triggering_actor\s*==\s*'github-actions\[bot\]'")
HUMAN_RUN = re.compile(r"github\.triggering_actor\s*!=\s*'github-actions\[bot\]'")
SUCCESS = re.compile(r"success\s*\(\s*\)", re.IGNORECASE)
STATUS_FN = re.compile(r"\b(always|failure|cancelled|success)\s*\(\s*\)", re.IGNORECASE)
QUOTED = re.compile(r"'(?:[^']|'')*'")
CONDITION_TOKEN = re.compile(QUOTED.pattern + r"|&&|\|\||[()\[\]]")
ALLOWED_TRIGGERS = {"push", "workflow_dispatch", "workflow_call"}
SCRIPT_SUFFIXES = {".sh", ".mjs", ".js", ".cjs", ".ts", ".py", ".ps1", ""}
SKIP_DIRS = {".git", "node_modules", ".github", "dist", "build", "target", ".agents", ".claude", "vendor",
             "tests", "test", "e2e", "__tests__"}


def load_yaml(text):
    try:
        import yaml  # type: ignore
    except ImportError:
        yaml = None
    if yaml is not None:
        # BaseLoader keeps every scalar a string ("true", "on"), so YAML 1.1's on: -> True never happens.
        return yaml.load(text, Loader=yaml.BaseLoader)
    ruby = shutil.which("ruby")
    if ruby:
        out = subprocess.run([ruby, "-ryaml", "-rjson", "-e",
            "puts JSON.dump(YAML.safe_load(STDIN.read, aliases: true))"],
            input=text, capture_output=True, text=True)
        if out.returncode == 0:
            data = json.loads(out.stdout)
            return stringify(data)
        raise ValueError(out.stderr.strip() or "ruby could not parse it")
    raise RuntimeError("no YAML parser: install PyYAML (python3 -m pip install --user pyyaml; on Windows "
                       "py -3 -m pip install --user pyyaml) or Ruby")


def stringify(node):
    """Ruby's YAML is 1.1-ish too: normalise to BaseLoader's all-strings shape."""
    if isinstance(node, dict):
        return {("on" if k is True else str(k)): stringify(v) for k, v in node.items()}
    if isinstance(node, list):
        return [stringify(v) for v in node]
    if node is None:
        return ""
    if isinstance(node, bool):
        return "true" if node else "false"
    return str(node)


def triggers(doc):
    on = doc.get("on", doc.get("true", ""))
    if isinstance(on, str):
        return {on} if on else set()
    if isinstance(on, list):
        return set(on)
    if isinstance(on, dict):
        return set(on)
    return set()


def requires_condition(condition, guard):
    """Recognize an exact guard or one required by a conjunction, ignoring quoted operators."""
    condition = condition.strip()
    if condition.startswith("${{") and condition.endswith("}}"):
        condition = condition[3:-2].strip()
    if guard.fullmatch(condition):
        return True

    depth = 0
    wrapped = condition.startswith("(")
    start = 0
    terms = []
    for match in CONDITION_TOKEN.finditer(condition):
        token = match.group()
        if token in ("(", "["):
            depth += 1
        elif token in (")", "]"):
            depth -= 1
            if depth < 0:
                return False
            if depth == 0 and match.end() < len(condition):
                wrapped = False
        elif depth == 0 and token == "||":
            return False
        elif depth == 0 and token == "&&":
            terms.append(condition[start:match.start()])
            start = match.end()

    if depth:
        return False
    if wrapped and condition.endswith(")"):
        return requires_condition(condition[1:-1], guard)
    return bool(terms) and any(requires_condition(term, guard) for term in (*terms, condition[start:]))


def check_workflow(path, text=None):
    errors = []
    say = lambda msg: errors.append(f"{path}: {msg}")
    try:
        if text is None:
            text = path.read_text(encoding="utf-8")
        doc = load_yaml(text)
    except RuntimeError:
        raise
    except Exception as exc:  # a file GitHub cannot parse fails its run on push, and mails
        say(f"is not valid YAML ({str(exc).splitlines()[0]})")
        return errors
    if not isinstance(doc, dict):
        say("is not a workflow (no mapping at the top)")
        return errors

    on = triggers(doc)
    bad = sorted(on - ALLOWED_TRIGGERS)
    if bad:
        say(f"triggers {', '.join(bad)}: only push, workflow_dispatch and workflow_call are allowed "
            "(a schedule mails its author, a pull_request run cannot hand off)")
    callable_only = on == {"workflow_call"}
    if not callable_only and "workflow_dispatch" not in on:
        say("has no workflow_dispatch trigger: the handoff job re-dispatches this workflow, so it needs one")

    def check_concurrency(where, conc, need_actor):
        if not conc:
            return
        if isinstance(conc, str):
            group, cancel = conc, "false"
        else:
            group, cancel = str(conc.get("group", "")), str(conc.get("cancel-in-progress", "false"))
        if cancel.strip().lower() != "false":
            say(f"{where}concurrency has cancel-in-progress: {cancel} - a cancelled run is mailed like a failed one; use false")
        if need_actor and "triggering_actor" not in group:
            say(f"{where}concurrency group does not depend on github.triggering_actor: a person's handoff run would "
                "queue behind (and can be cancelled by) the bot's run. Give handoff runs their own group, e.g. "
                "${{ github.triggering_actor != 'github-actions[bot]' && format('handoff-{0}', github.run_id) || ... }}")

    check_concurrency("", doc.get("concurrency"), need_actor=not callable_only)

    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        say("has no jobs")
        return errors

    if not callable_only:
        handoff = jobs.get("handoff")
        if not isinstance(handoff, dict):
            say("has no `handoff` job (a person-triggered run must only hand the work to the bot; see AgentSuite/ci.md)")
        else:
            cond = str(handoff.get("if", ""))
            if not requires_condition(cond, HUMAN_RUN):
                say(f"job handoff: if must be github.triggering_actor != '{BOT}' (it is: {cond or 'unset'})")
            if handoff.get("needs"):
                say("job handoff: must not need other jobs")
            runs_on = str(handoff.get("runs-on", ""))
            if not runs_on.startswith("ubuntu-"):
                say(f"job handoff: runs-on must be an ubuntu runner (it is: {runs_on or 'unset'})")
            perms = handoff.get("permissions") or {}
            if not isinstance(perms, dict) or perms.get("actions") != "write":
                say("job handoff: needs permissions: actions: write (to dispatch the workflow as the bot)")
            steps = handoff.get("steps") or []
            if "gh workflow run" not in json.dumps(steps):
                say("job handoff: no step runs `gh workflow run` - it hands nothing off")

    bot_only = set()
    gated_by_needs = {}
    for name, job in jobs.items():
        if not isinstance(job, dict):
            say(f"job {name}: not a mapping")
            continue
        where = f"job {name}: "
        if str(job.get("continue-on-error", "")).strip() != "true":
            say(where + "needs `continue-on-error: true` (literal): a failed job must not turn the run red")
        timeout = str(job.get("timeout-minutes", "")).strip()
        if not timeout.isdigit() and "uses" not in job:
            say(where + "needs timeout-minutes")
        check_concurrency(where, job.get("concurrency"), need_actor=False)
        if name == "handoff" or callable_only:
            continue
        cond = str(job.get("if", ""))
        if requires_condition(cond, BOT_RUN):
            bot_only.add(name)
            continue
        needs = job.get("needs")
        if isinstance(needs, str):
            needs = [needs]
        elif not isinstance(needs, list):
            needs = []
        needs = {need for need in needs if isinstance(need, str) and need}
        status = STATUS_FN.search(QUOTED.sub("''", cond))
        if not needs:
            say(where + f"must run only in the bot's run: add `if: github.triggering_actor == '{BOT}'`")
        elif status and not requires_condition(cond, SUCCESS):
            say(where + f"uses {status.group(0)}, which can run it even when what it needs was skipped "
                f"(a person's run): add `github.triggering_actor == '{BOT}' &&` to its if")
        else:
            gated_by_needs[name] = needs

    # The default success check skips a job if any dependency was skipped in a person's run.
    while True:
        inherited = {name for name, needs in gated_by_needs.items() if needs & bot_only}
        if inherited <= bot_only:
            break
        bot_only.update(inherited)
    for name in gated_by_needs:
        if name not in bot_only:
            say(f"job {name}: must run only in the bot's run: add `if: github.triggering_actor == '{BOT}'` or need a bot-only job")

    if re.search(r"uses:\s*['\"]?actions/(upload|download)-artifact", text):
        say("uses actions/upload-artifact or download-artifact: the account's artifact quota fills and then every run "
            "fails; attach to the release or write the run summary instead")
    return errors


def script_path(path):
    return (path.suffix in SCRIPT_SUFFIXES and path.name != "check-workflows.py"
            and not any(part in SKIP_DIRS for part in path.parts[:-1])
            and bool(path.suffix or path.as_posix().startswith(("tools/", "scripts/", "bin/", ".githooks/"))))


def check_script(path, text):
    """`gh run rerun` re-runs as the person (the bot-only jobs then skip); `gh run cancel` makes a cancelled run."""
    errors = []
    for n, line in enumerate(text.splitlines(), 1):
        if re.search(r"\bgh\s+run\s+rerun\b", line):
            errors.append(f"{path}:{n}: `gh run rerun` runs as you, so the bot-only jobs skip: re-dispatch instead "
                          "(gh workflow run <file> --ref <ref> -f ...; its handoff job passes it to the bot)")
        if re.search(r"\bgh\s+run\s+cancel\b", line):
            errors.append(f"{path}:{n}: `gh run cancel` makes a cancelled run, and GitHub mails cancelled runs like "
                          "failed ones: let the bot's run finish (its jobs are continue-on-error)")
    return errors


def check_scripts(root):
    errors = []
    try:
        listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True)
        files = [root / f for f in listed.stdout.split("\0") if f]
    except (subprocess.CalledProcessError, FileNotFoundError):
        files = [p for p in root.rglob("*") if p.is_file()]
    for path in files:
        rel = path.relative_to(root)
        if not script_path(rel):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        errors += check_script(rel.as_posix(), text)
    return errors


def check_repo(root):
    root = Path(root).resolve()
    flows = sorted((root / ".github" / "workflows").glob("*.y*ml"))
    errors = []
    for flow in flows:
        errors += check_workflow(flow)
    errors += check_scripts(root)
    # Workflow messages begin with the file's absolute path; show it repo-relative, with / on Windows too.
    for flow in flows:
        errors = [e.replace(str(flow), flow.relative_to(root).as_posix()) for e in errors]
    return errors, len(flows)


def check_hook(root):
    """Check that Git can run a pre-push hook in this checkout, including linked worktrees."""
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-path", "hooks/pre-push"],
                            capture_output=True, text=True)
    if result.returncode != 0:
        return ["cannot resolve the pre-push hook; choose a Git checkout"]
    hook = Path(root).resolve() / result.stdout.rstrip("\r\n")
    if not hook.is_file() or not os.access(hook, os.X_OK):
        return [f"pre-push hook is missing or not executable: {hook}"]
    return []


def outgoing_refs(lines):
    """A pre-push line is local-ref local-sha remote-ref remote-sha. Deletions have no incoming tree."""
    refs = {}
    for line in lines:
        fields = line.split()
        if len(fields) != 4 or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", fields[1]):
            raise RuntimeError("invalid pre-push input")
        _, sha, destination, _ = fields
        if sha.strip("0"):
            refs.setdefault(sha, []).append(destination)
    return refs


def check_snapshot(root, sha):
    """Check the actual pushed Git blobs without consulting the index or working files."""
    git = ["git", "--no-replace-objects", "-C", str(root)]
    try:
        tree = subprocess.run(git + ["ls-tree", "-rz", sha], check=True, capture_output=True).stdout
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"could not list the tree for {sha}: {exc.stderr.decode(errors='replace').strip()}") from exc

    files = []
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        header, name = entry.split(b"\t", 1)
        _, kind, oid = header.split()
        path = PurePosixPath(name.decode("utf-8", errors="surrogateescape"))
        workflow = path.parent == PurePosixPath(".github/workflows") and path.match("*.y*ml")
        if kind == b"blob" and (workflow or script_path(path)):
            files.append((path, oid, workflow))

    errors = []
    count = 0
    if not files:
        return errors, count
    # Batch blob reads in one Git process. A file supplies its input so the pipe cannot block while sending the IDs.
    with tempfile.TemporaryFile() as requests:
        requests.writelines(oid + b"\n" for _, oid, _ in files)
        requests.seek(0)
        with subprocess.Popen(git + ["cat-file", "--batch"], stdin=requests, stdout=subprocess.PIPE) as blobs:
            for path, oid, workflow in files:
                header = blobs.stdout.readline().split()
                if len(header) != 3 or header[:2] != [oid, b"blob"] or not header[2].isdigit():
                    raise RuntimeError(f"could not read {path} from {sha}")
                size = int(header[2])
                content = blobs.stdout.read(size)
                if len(content) != size or blobs.stdout.read(1) != b"\n":
                    raise RuntimeError(f"incomplete Git blob for {path} from {sha}")
                count += int(workflow)
                try:
                    text = content.decode("utf-8")
                except UnicodeDecodeError:
                    if workflow:
                        errors.append(f"{path}: is not valid UTF-8")
                    continue
                errors += check_workflow(path, text) if workflow else check_script(path, text)
            if blobs.wait():
                raise RuntimeError(f"could not read the tree for {sha}")
    return errors, count


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--push", action="store_true", help="check the refs from pre-push standard input")
    modes.add_argument("--check-hook", action="store_true", help="also require an executable pre-push hook for checkouts with workflows")
    parser.add_argument("repos", nargs="*", default=["."])
    args = parser.parse_args(argv)
    try:
        if args.push:
            if len(args.repos) != 1:
                parser.error("--push requires one repository")
            targets = [(args.repos[0], sha, ", ".join(destinations)) for sha, destinations in outgoing_refs(sys.stdin).items()]
        else:
            targets = [(root, None, None) for root in args.repos]
    except RuntimeError as exc:
        print(f"check-workflows: {exc}", file=sys.stderr)
        return 2

    failed = False
    for root, sha, destination in targets:
        name = Path(root).resolve().name
        if sha:
            name += f" ({destination} at {sha[:12]})"
        try:
            errors, count = check_snapshot(root, sha) if sha else check_repo(root)
            if args.check_hook and count:
                errors += check_hook(root)
        except (RuntimeError, OSError) as exc:
            print(f"check-workflows: {name}: {exc}", file=sys.stderr)
            return 2
        if errors:
            failed = True
            print(f"check-workflows: {name}: {len(errors)} problem(s) - see AgentSuite/ci.md")
            for e in errors:
                print("  " + e)
        else:
            print(f"check-workflows: {name}: {count} workflow(s) follow the quiet-CI contract")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
