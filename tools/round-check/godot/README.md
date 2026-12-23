# round-check for Godot

The Godot half of the rounded-corner gate (`../../../rounded.md`). It draws a project's screens with the real
renderer in a window nobody sees, lists every rounded shape on them, and measures each corner with the shared
meter (`../meter.mjs`). It fails when an outline on a curve is under 2 device pixels, a curve has hard steps, or a
bitmap is stretched.

| file | what it does |
| --- | --- |
| `run.sh` | lint, then one hidden Godot run of the project's scenes script, then `check.mjs` |
| `lint.py` | static lint of `project.godot`, `.tscn`/`.tres` and `.gd` (no Godot needed, any system) |
| `round_check.gd` | loaded by the scenes script: the window, the matrix of scales and sizes, and `shoot()` |
| `check.mjs` | measures every `<label>.png` + `.json` pair, groups failures by drawing line, writes crops |

Needs Godot 4, Node and Python 3. macOS with Godot 4.8 is verified. `run.sh` has a Windows branch (Git Bash) that
has not been run, and no project has been drawn with Godot 4.6 yet, the version the games ship with.

## Wire it into a project

1. **One drawing layer.** Route every rounded shape through the project's style file (QuipMind: `ui/style.gd`
   `box`, `ring`, `disc`, `gauge`, `picture`, `stroke`). Give it `static var rounds: Variant = null` and append a
   note for each shape drawn while it is an Array:
   `{item, rect, r, stroke, stroke_color, xf, shadow, stack: get_stack()}`. `rect`, `r` and `stroke` are in the
   item's own units; `xf` is the transform set with `draw_set_transform` (wrap that call so it is remembered).
   Controls that draw a theme `StyleBoxFlat` need no note: `shoot()` reads them from the tree, a dialog's own
   buttons and frame (`embedded_border`) included. A shape with `r` 0 is not measured but hides what it is drawn
   over: note a dimmed backdrop that way, or the shapes under it are read as faint outlines.
2. **Switches for the scenes script**, never set by the app: `shots` (no drop shadows or glows, animations at
   their end), a display scale to lay out for, dark or light, and "leave the window alone" (no `min_size`,
   no `move_to_center`). Turn off anything that reads the network (an updater's `os_name`, `automatic`).
3. **`tests/round.gd`**, a `SceneTree` script: `load(OS.get_environment("ROUND_CHECK_GD"))`, `await
   rc.hide_window(self)`, then for each `rc.matrix()` run set the scale, `rc.resize(self, run["px"])`, and for each
   theme and scene `await rc.shoot(self, label, Style.rounds, ["res://ui/style.gd"])`. Seed every random source so
   a failure is there again on the next run. Print the drawing lines no scene showed (`found["sites"]`).
4. **`tools/round-check.sh`** in the project calls `run.sh . tests/round.gd` (`-- runs=1280x800@1,393x852@1.5`
   for a fast sample, nothing for 100%, 125%, 150% and 200% at both sizes) and is called from the project's test
   or release lane, with `--lint` (lint.py alone, any system, no Godot) in the fast lane and the drawn scenes
   where a display is at hand (`run.sh` waits for other Godot runs, `ROUND_CHECK_SECONDS` is its time limit,
   900 by default). A shape the meter judges wrongly goes in `tests/round-ignore.json` as
   `[{"match": "ui/file.gd:123", "reason": "..."}]`; an entry that matches nothing is reported.

Never edit `run.sh` while a run is going: bash reads it as it goes.

## Causes confirmed in Godot 4.8 (GL Compatibility), and their fixes

- **A 1 pixel `StyleBoxFlat` border on rounded corners.** Straight edges read 1.00 px of ink, curves 0.6 to 0.9:
  the corner looks thin and stepped. 2 px reads 1.67 to 1.84 on the curve. Fix: the style layer raises any border
  on a rounded box to 2 device pixels (`maxi(edge, 2)`; under a content scale `ceili(2.0 / scale)` units).
- **`draw_circle`, `draw_arc`, `draw_polyline` without `antialiased`**: softness 0.00, hard steps. An anti-aliased
  arc 1.0 wide reads 0.98 px, 1.5 reads 1.45, 2.0 reads 1.95. Fix: `antialiased = true` and width at least 2.
- **Fractional positions.** A box at x = 10.6 spreads each edge over two pixel rows. Fix: round the rect to whole
  device pixels when the item draws upright and unscaled (`Style.snap`). Godot itself draws a Control from a whole
  pixel (`gui/common/snap_controls_to_pixels`) while `get_global_transform_with_canvas()` still gives the fraction:
  round the item's origin first, or a control its layout put at x = 10.4 is spread all the same.
- **A scaled draw transform shrinks the soft edge.** `anti_aliasing_size` is in the item's units: drawn under
  `draw_set_transform` at 0.4 the edge is 0.4 px and reads as hard (softness 0.22 to 0.27). Fix:
  `anti_aliasing_size = 1.0 / that scale`, and `corner_detail` from the radius in device pixels. The window's
  content scale needs no such fix: Godot 4.8 allows for it (softness 0.53 to 0.56 at 150% and 200% with the
  default size), and dividing by it as well makes the edge hard (0.26).
- **An invisible border.** A `StyleBoxFlat` with a border width and a transparent border colour draws its fill
  with a hard, stepped edge (softness 0.19). Fix: width 0 when the colour's alpha is 0.
- **A selected state that widens the outline** (`3 if on else 1`). Fix: one width, the state changes colour or fill.
- **A fill drawn over its track's outline** (score bars, a tab's pill in a 1 px bar). Fix: draw the outline last
  as an outline-only box, or inset the fill by the outline's width.
- **A square texture under a rounded frame**: its corners show outside the curve. Fix: draw it as a rounded
  polygon with UVs, 1 px inside the frame so the frame's outline covers the polygon's hard edge.
- **A square fill or grid line in the corner of a rounded outline** (a board's corner cell): it shows outside the
  curve, and the meter does not report it, so look at the picture. Fix: keep it inside the box less the outline's
  width (GameMind's `Style.within`).
- **Outlines a pixel apart or on top of each other** (low list rows, a chosen cell beside its board's outline, a
  second rim inside a small card): each passes by itself. Look for them in the smallest window at 100%, and keep
  3 pixels between, or leave the inner one out.
- **Generated icon textures** (16 px dots, arrows) stretched by a content scale of 2. Fix: make the image at
  `16 * ceil(scale)` pixels and `set_size_override(Vector2i(16, 16))`.
- Not found in these projects, still linted: stretch mode `viewport`, `allow_hidpi=false`, `anti_aliasing = false`.

## Where the meter is adjusted

`check.mjs` calls the meter's own `measure()` with limits changed per box, because a Godot render differs from a
browser's in these ways (each was confirmed on a render; the meter itself is not edited here):

- an outline with a radius under 6 px is not measured (10 degree bins are shorter than a pixel); its width is
  still linted from the drawing data;
- under 11 px the per-bin check is off, the curve's whole ink is still judged;
- a box with a neighbour within 6 px of one edge, outside it or inside (a picture in a frame), is judged on its
  curve's ink only: the meter reads the neighbour as part of the straight edge (4.87 px against 2.17 on the curve);
- softness is not judged for a box with a drop shadow, nor for a fill lying just inside another box's outline.

`round_check.gd` also leaves out what cannot be judged: shapes under 12 px, rotated or unevenly scaled shapes
(counted as `skipped`), corners under a later shape, under an open dialog or outside a clipping parent, and
controls in a closed dialog.

## The window nobody sees

`run.sh` starts Godot through a small bundle whose `Info.plist` sets `LSUIElement` and whose executable is a
symlink to the installed Godot (no Dock icon, nothing copied or re-signed), with `__CFBundleIdentifier` set so
Godot does not activate itself. A temporary `override.cfg` makes the window borderless, transparent and
unfocusable at 64 x 64; `hide_window()` moves it far off screen after the first frame. An off-screen window is
not drawn by itself, so `shoot()` calls `RenderingServer.force_draw()` before it reads the picture. One Godot at a
time: `run.sh` holds a lock and waits for any running Godot, and stops only the process it started.
