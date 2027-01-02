# Rounded corners

Pixelated rounded corners have been sent back many times. No UI work is done, and no review passes, until every rounded corner is smooth at every display scale and window size. This is checked by a tool, not by eye alone.

## What goes wrong

- **Thin outlines.** An outline under two device pixels wide draws its straight edges on whole pixels at full strength, and its curves spread over neighbouring pixels at part strength. The curve then looks thinner than the rest and stair-stepped. A 1 px CSS border does this on every screen below 200% scale: Windows at 100%, 125%, 150% and 175%, and browser zoom in between. A Retina Mac or a phone hides it, so it is never found there.
- **No anti-aliasing.** A shape drawn with hard edges, or a small bitmap scaled up.
- **Low resolution.** A canvas, viewport or cached layer drawn at fewer pixels than the screen shows, then stretched.

## The rule

1. **Every outline on a rounded shape is at least two device pixels wide, at every scale.** That holds for quiet outlines too. Width, not colour, is what keeps the curve whole.
2. Every curve is anti-aliased, and nothing with a curve is drawn below the screen's resolution.
3. A selected state changes an outline's colour, never its width, so nothing moves.

## The fix, by stack

- **CSS.** Keep one width for outlines and use it for every border on a rounded box:

  ```css
  :root { --ring: 1px; }
  @media (max-resolution: 1.99dppx) { :root { --ring: 2px; } }
  .chip { border: var(--ring) solid var(--line); border-radius: 999px; }
  ```

  Below 200% scale the outline is 2 CSS px (2 to 3 device px); from 200% up it is 1 CSS px (2 or more device px). Do not use 1.5px: browsers round border widths down to whole device pixels. The same goes for `outline` and for rings drawn with `box-shadow`.
- **React Native for web.** The same variable, through the app's shared style layer: `borderWidth: RING`, where `RING` is `'var(--ring)'` on web and `1` on iOS and Android. Never a bare `borderWidth: 1` on a box with a radius.
- **Beside each other.** Two outlined controls never touch: their lines join into one thick line. The check cannot see this, so look for it. A stripe or bar of the outline's colour is a wider side of the same border, never a second shape laid against it: two softened curves of one colour leave a seam. A focus ring needs room inside whatever clips it, or it goes inside the box (`outline-offset: -2px`).
- **Layout after the change.** Below 200% scale each outlined box grows by 1 px a side. Search for code that adds up sizes with a literal border (`+ 2`, row pitches, scroll budgets, children placed from a bordered box) and give it the real width; MindSuite's `src/ring.ts` has `useRingPx()` for this, and `ringPad(n)` for padding that shrinks as the outline grows, so the box keeps its size. Then run the project's layout tests at 1x: a card that no longer fits by 2 px is a defect of the change, not of the test.
- **Canvas.** Size the backing store by `devicePixelRatio` and redraw when it changes. Stroke rounded shapes at `max(1, 2 / devicePixelRatio)` CSS px or more.
- **SVG.** No `shape-rendering: crispEdges` on anything curved. Outlines of rounded shapes follow the same two-device-pixel rule.
- **Godot.** See [tools/round-check/godot/README.md](tools/round-check/godot/README.md).
- **Native drawing (JUCE, Core Graphics, GDI+, Direct2D).** Anti-aliasing on, stroke width `max(1, 2 / scale)` points for rounded outlines, and no cached image drawn above the scale it was made at.

## The check

`tools/round-check/` measures screenshots taken at true device pixels.

```sh
node tools/round-check/web.mjs --config round-check.config.mjs --out /tmp/round   # web pages and web apps
node tools/round-check/measure.mjs shot.png boxes.json                             # any other stack
```

- `web.mjs` opens each scene in headless Chromium at display scales from 100% to 300%, both as desktop systems scale (layout in device pixels) and as phones do, at several window widths. It finds every rounded box on screen and measures its corners. It needs Playwright from the project, or `--playwright <folder>`.
- `measure.mjs` takes a screenshot and a list of the rounded boxes in it, for stacks that draw their own UI. The app writes both from a test run at each scale.
- A failure names the box, the scale and the corner, and saves an enlarged crop to look at.
- Each project with a UI runs the check in its preflight, over scenes that show every kind of rounded control in each state (plain, selected, focused, disabled; dark and light). A new control is added to the scenes in the same change.
- An entry in a config's `ignore` list needs a reason that would satisfy the owner.

## In a UI pass or review

Run the check and read its result before anything else. Then open its crops, or your own screenshots at 100% and 125% scale enlarged six times, and look at the curves: pills, chips, buttons, cards, fields, avatars, toggles, focus rings, progress rings and anything drawn on a canvas. A capture from a Retina screen proves nothing about a 125% Windows screen.
