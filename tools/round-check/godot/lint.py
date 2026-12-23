#!/usr/bin/env python3
"""Fails on the causes of pixelated rounded corners that can be read from a Godot project's files.

    python3 lint.py project-dir [more files or folders]

It needs no Godot and no screen, so it runs in every test lane, on any machine. The rendered check
(run.sh) is the proof; this is what stops the known causes from coming back between rendered runs.

  project.godot   stretch mode "viewport" (the whole UI is drawn small, then stretched) and
                  allow_hidpi off (a Retina screen gets a half-resolution window)
  .tscn / .tres   a StyleBoxFlat with rounded corners and anti_aliasing off, an outline under two
                  pixels wide, or too few corner segments
  .gd             anti_aliasing turned off on a style box; draw_circle, draw_arc and draw_polyline
                  without their antialiased argument set, or with a width whose least value is
                  under two pixels

A line that is right as it stands (a straight polyline, a dot too small to have a curve) says so
at its end:   # round-ok: <the reason>
Folders named .godot, build, export, tests and addons are not read.
"""
import os
import re
import sys

MIN_OUTLINE = 2.0
SKIP_DIRS = {'.godot', '.git', 'build', 'export', 'tests', 'addons', 'node_modules'}
OK = re.compile(r'#\s*round-ok:\s*\S')

# name: (position of `antialiased`, position of `width`), counted from 0
DRAWS = {
    'draw_circle': (5, 4),         # position, radius, color, filled, width, antialiased
    'draw_arc': (7, 6),            # center, radius, start, end, points, color, width, antialiased
    'draw_polyline': (3, 2),       # points, color, width, antialiased
    'draw_polyline_colors': (3, 2),
}
CALL = re.compile(r'(?<![A-Za-z0-9_])(' + '|'.join(DRAWS) + r')\s*\(')
NUMBER = re.compile(r'^-?\d+(\.\d+)?$')
FLOOR = re.compile(r'^max[fi]?\(\s*(\d+(?:\.\d+)?)\s*,')


def split_args(text, start):
    """The arguments of the call whose `(` is at text[start - 1]: (list of strings, index after `)`)."""
    args, depth, cur, i, quote = [], 0, [], start, None
    while i < len(text):
        ch = text[i]
        if quote:
            cur.append(ch)
            if ch == '\\':
                cur.append(text[i + 1]); i += 1
            elif ch == quote:
                quote = None
        elif ch in '"\'':
            quote = ch; cur.append(ch)
        elif ch == '#':  # a comment runs to the end of its line
            while i < len(text) and text[i] != '\n':
                i += 1
            continue
        elif ch in '([{':
            depth += 1; cur.append(ch)
        elif ch in ')]}':
            if depth == 0:
                last = ''.join(cur).strip()
                if last or args:
                    args.append(last)
                return args, i + 1
            depth -= 1; cur.append(ch)
        elif ch == ',' and depth == 0:
            args.append(''.join(cur).strip()); cur = []
        else:
            cur.append(ch)
        i += 1
    return args, i


def thin(width):
    """Whether a width argument can be read as under two pixels: a literal, or max(literal, ...)."""
    w = width.replace(' ', '')
    if NUMBER.match(w):
        return 0 < float(w) < MIN_OUTLINE
    m = FLOOR.match(w)
    return bool(m) and float(m.group(1)) < MIN_OUTLINE


def lint_gd(path, text, problems):
    lines = text.split('\n')
    starts, pos = [], 0
    for line in lines:
        starts.append(pos); pos += len(line) + 1

    def line_of(index):
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= index:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def excused(first, last):
        return any(OK.search(lines[k]) for k in range(first, min(last, len(lines) - 1) + 1))

    for n, line in enumerate(lines):
        code = line.split('#', 1)[0]
        if re.search(r'\banti_aliasing\s*=\s*false\b', code) and not OK.search(line):
            problems.append((path, n + 1, 'anti_aliasing is turned off on a style box: rounded corners need it on'))
    for m in CALL.finditer(text):
        first = line_of(m.start())
        before = lines[first][:m.start() - starts[first]]
        if '#' in before or re.search(r'\bfunc\s+$', before):
            continue
        args, end = split_args(text, m.end())
        if excused(first, line_of(end - 1)):
            continue
        name = m.group(1)
        aa_at, width_at = DRAWS[name]
        if len(args) <= aa_at or args[aa_at] == 'false':
            problems.append((path, first + 1, f'{name}() without antialiased = true: the curve is drawn with hard pixel steps'))
        outline = name != 'draw_circle' or (len(args) > 3 and args[3] == 'false')
        if outline and len(args) > width_at and thin(args[width_at]):
            problems.append((path, first + 1, f'{name}() with a width that can be under {MIN_OUTLINE:g} pixels ({args[width_at]}): a curve that thin breaks up'))


def lint_resource(path, text, problems):
    """StyleBoxFlat resources in a .tscn or .tres file."""
    whole_is_flat = bool(re.search(r'^\[gd_resource type="StyleBoxFlat"', text, re.M))
    marks = [(m.start(), m.group(1), m.group(2)) for m in re.finditer(r'^\[(\w+)([^\]]*)\]', text, re.M)]
    for k, (at, kind, rest) in enumerate(marks):
        flat = (kind == 'sub_resource' and 'type="StyleBoxFlat"' in rest) or (kind == 'resource' and whole_is_flat)
        if not flat:
            continue
        body = text[at:marks[k + 1][0] if k + 1 < len(marks) else len(text)]
        if OK.search(body):
            continue
        line = text.count('\n', 0, at) + 1
        props = dict(re.findall(r'^(\w+)\s*=\s*(.+)$', body, re.M))
        radius = max([int(float(v)) for p, v in props.items() if p.startswith('corner_radius_')] or [0])
        if radius < 3:
            continue
        if props.get('anti_aliasing', 'true').strip() == 'false':
            problems.append((path, line, 'a StyleBoxFlat with rounded corners has anti_aliasing off'))
        widths = [int(float(v)) for p, v in props.items() if p.startswith('border_width_')]
        if any(0 < w < MIN_OUTLINE for w in widths):
            problems.append((path, line, f'a StyleBoxFlat with rounded corners has an outline {min(w for w in widths if w > 0)} pixel wide: it needs {MIN_OUTLINE:g}'))
        detail = int(float(props.get('corner_detail', '8')))
        if detail < 4 or (radius > 12 and detail < 8):
            problems.append((path, line, f'a StyleBoxFlat with a {radius} pixel radius has corner_detail {detail}: too few segments'))


def lint_project(path, text, problems):
    for n, line in enumerate(text.split('\n')):
        s = line.strip()
        if OK.search(s):
            continue
        if re.match(r'window/stretch/mode\s*=\s*"viewport"', s):
            problems.append((path, n + 1, 'stretch mode "viewport" draws the UI at the base size and stretches it: use "canvas_items" or "disabled"'))
        if re.match(r'window/dpi/allow_hidpi\s*=\s*false', s):
            problems.append((path, n + 1, 'allow_hidpi is off: a high-resolution screen gets a stretched low-resolution window'))


def files_under(root):
    if os.path.isfile(root):
        yield root
        return
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if name == 'project.godot' or name.endswith(('.gd', '.tscn', '.tres')):
                yield os.path.join(folder, name)


def lint(paths):
    problems = []
    count = 0
    for root in paths:
        for path in files_under(root):
            count += 1
            with open(path, encoding='utf-8') as f:
                text = f.read()
            if path.endswith('.gd'):
                lint_gd(path, text, problems)
            elif path.endswith(('.tscn', '.tres')):
                lint_resource(path, text, problems)
            else:
                lint_project(path, text, problems)
    return problems, count


def main(argv):
    if len(argv) < 2 or argv[1] in ('-h', '--help'):
        print(__doc__)
        return 2
    problems, count = lint(argv[1:])
    base = os.path.abspath(argv[1]) if os.path.isdir(argv[1]) else os.getcwd()
    for path, line, what in problems:
        print(f'LINT {os.path.relpath(os.path.abspath(path), base)}:{line}: {what}')
    print(f"{'FAILED' if problems else 'ok'}: {len(problems)} rounded-corner lint finding{'' if len(problems) == 1 else 's'} in {count} files.")
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
