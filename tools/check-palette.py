#!/usr/bin/env python3
"""Check an app's palette/palette.json against the AgentSuite palette standard (AgentSuite/palettes.md).

    python3 tools/check-palette.py APP_DIR [--json]     validate APP_DIR/palette/palette.json
    python3 tools/check-palette.py --template           print the default palette for new apps

Exit 0 = OK (one line), 1 = failures (each listed with the measured ratio). Python 3.10+, no dependencies.
Luminance and contrast use the same maths as tools/palette.mjs (WCAG 2.x).
"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
HEX = re.compile(r"#[0-9a-fA-F]{6}")
ROLES = ["background", "surface", "border", "text", "text-muted", "heading-1", "heading-2", "heading-3", "link",
         "accent", "code-text", "code-background", "highlight-background", "selection-background"]
COLORS = ["black", "gray", "red", "orange", "amber", "green", "blue", "purple"]
TEXT_ROLES = ["text", "text-muted", "heading-1", "heading-2", "heading-3", "link", "code-text"]
MODES = ("light", "dark")


def luminance(hex_value):
    def linear(i):
        c = int(hex_value[1 + 2 * i:3 + 2 * i], 16) / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * linear(0) + 0.7152 * linear(1) + 0.0722 * linear(2)


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def validate(data):
    """Return a list of (rule, message) failures."""
    fails = []
    if not isinstance(data, dict):
        return [("format", "palette.json must be a JSON object")]
    if data.get("format") != "agentsuite-palette":
        fails.append(("format", f'format must be "agentsuite-palette" (found {data.get("format")!r})'))
    if data.get("version") != 1 or isinstance(data.get("version"), bool):
        fails.append(("format", f"version must be 1 (found {data.get('version')!r})"))

    valid = {}  # "section.name" -> {"light": hex, "dark": hex} for entries that are complete and well formed

    def section(name, required, minimum_ok=True):
        body = data.get(name)
        if not isinstance(body, dict):
            fails.append(("missing", f"{name}: section is missing or not an object"))
            return
        for key in required:
            if key not in body:
                fails.append(("missing", f"{name}.{key}: required entry is missing"))
        for key, entry in body.items():
            ok = True
            if not isinstance(entry, dict):
                fails.append(("variant", f"{name}.{key}: must be an object with light and dark"))
                continue
            for mode in MODES:
                value = entry.get(mode)
                if value is None:
                    fails.append(("variant", f"{name}.{key}: {mode} variant is missing"))
                    ok = False
                elif not isinstance(value, str) or not HEX.fullmatch(value):
                    fails.append(("hex", f"{name}.{key}.{mode}: {value!r} is not #rrggbb"))
                    ok = False
            if ok:
                valid[f"{name}.{key}"] = {mode: entry[mode].lower() for mode in MODES}

    section("roles", ROLES)
    section("colors", COLORS)
    if "ink" in data:
        section("ink", ["black"])

    def check(label, fg, bg_label, bg, mode, minimum):
        ratio = contrast(fg, bg)
        if ratio < minimum:
            fails.append(("contrast", f"{label} ({mode}) {fg} on {bg_label} {bg}: {ratio:.2f}:1, needs {minimum:g}:1"))

    def role(name):
        return valid.get(f"roles.{name}")

    for mode in MODES:
        background, surface = role("background"), role("surface")
        for name in TEXT_ROLES:
            entry = role(name)
            if not entry:
                continue
            for bg_label, bg in (("background", background), ("surface", surface)):
                if bg:
                    check(f"roles.{name}", entry[mode], bg_label, bg[mode], mode, 4.5)
        for key, entry in valid.items():
            if key.startswith("colors."):
                for bg_label, bg in (("background", background), ("surface", surface)):
                    if bg:
                        check(key, entry[mode], bg_label, bg[mode], mode, 4.5)
        pairs = [("code-text", "code-background"), ("text", "highlight-background"), ("text", "selection-background")]
        for fg_name, bg_name in pairs:
            fg, bg = role(fg_name), role(bg_name)
            if fg and bg:
                check(f"roles.{fg_name}", fg[mode], f"roles.{bg_name}", bg[mode], mode, 4.5)
        for bg_name in ("highlight-background", "selection-background"):
            bg = role(bg_name)
            if bg:
                for key, entry in valid.items():
                    if key.startswith("colors."):
                        check(key, entry[mode], f"roles.{bg_name}", bg[mode], mode, 4.5)
        accent = role("accent")
        if accent and background:
            check("roles.accent", accent[mode], "background", background[mode], mode, 3)
    dark_background = role("background")
    if dark_background:
        for key, entry in valid.items():
            if key.startswith("ink."):
                check(key, entry["dark"], "background", dark_background["dark"], "dark", 3)
    return fails


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app_dir", nargs="?")
    parser.add_argument("--json", action="store_true", help="machine-readable result")
    parser.add_argument("--template", action="store_true", help="print the default palette and exit")
    args = parser.parse_args(argv)
    if args.template:
        sys.stdout.write((ROOT / "templates/palette.json").read_text(encoding="utf-8"))
        return 0
    if not args.app_dir:
        parser.error("APP_DIR is required")
    path = Path(args.app_dir) / "palette" / "palette.json"
    fails = []
    if not path.is_file():
        fails.append(("missing", f"{path}: not found (every app keeps palette/palette.json; see palettes.md)"))
    else:
        try:
            fails = validate(json.loads(path.read_text(encoding="utf-8-sig")))
        except (ValueError, OSError) as error:
            fails.append(("format", f"{path}: unreadable JSON ({error})"))
    if args.json:
        print(json.dumps({"ok": not fails, "path": str(path), "failures": [{"rule": r, "message": m} for r, m in fails]}, indent=1))
    elif fails:
        for rule, message in fails:
            print(f"{path}: [{rule}] {message}", file=sys.stderr)
    else:
        print(f"OK {path}: palette passes")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
