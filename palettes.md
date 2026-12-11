# Palettes

Every app keeps its content colours (text and ink/strokes) in one file with light and dark variants, so both modes are correct by construction and checkable.

## Location and format

`palette/palette.json` at the app's root (in a monorepo, each app's own folder). It is the single source of the app's content colours. CSS variables, Swift assets and the like are generated from it or must match it: the checker verifies the file, and each app adds its own test that its stylesheet or theme matches it. New apps start from [templates/palette.json](templates/palette.json).

```json
{ "format": "agentsuite-palette", "version": 1,
  "roles":  { "text": { "light": "#1c1c1e", "dark": "#e8e8ea" } },
  "colors": { "red":  { "light": "#c62828", "dark": "#ff8a80" } },
  "ink":    { "red":  { "light": "#F2542D", "dark": "#FF8A6E" } } }
```

- `roles` (required): `background`, `surface`, `border`, `text`, `text-muted`, `heading-1`, `heading-2`, `heading-3`, `link`, `accent`, `code-text`, `code-background`, `highlight-background`, `selection-background`.
- `colors` (required): named text colours `black`, `gray`, `red`, `orange`, `amber`, `green`, `blue`, `purple`.
- `ink`: named pen/stroke colours. Required only for apps that draw strokes (others omit it); when present it needs at least `black`.
- Every entry is `{ "light": "#rrggbb", "dark": "#rrggbb" }`. Case is ignored when comparing. Extra keys are allowed.

## Contrast (WCAG 2.x relative luminance)

In each mode:

- `text`, `text-muted`, `heading-1..3`, `link`, `code-text` and every `colors` entry: at least 4.5:1 against both `background` and `surface`.
- `code-text` at least 4.5:1 against `code-background`; `text` and every `colors` entry at least 4.5:1 against `highlight-background` and `selection-background` (coloured text stays readable when highlighted or selected).
- `accent` at least 3:1 against `background`.
- Every `ink` dark variant at least 3:1 against the dark `background`. Ink light variants are the authored pen colours and have no minimum.

## Storage

User content stores the authored colour (or a palette name), never a mode-specific one; adaptation happens at display time. Print, PDF and Word exports use the light variants.

## Adapting a colour

`adapt(hex, background, palette)` shows an authored colour (any ink or colour on a background other than the one it was authored on). Output is lowercase `#rrggbb`. A background with relative luminance below 0.18 is dark.

1. If the background is dark and `hex` equals the `light` value of an `ink` or `colors` entry (case-insensitive; `ink` first), return that entry's `dark` value. If the background is light and `hex` equals a `dark` value, return its `light` value.
2. Else if `contrast(hex, background)` is at least 3, return `hex` unchanged.
3. Else keep the colour's OKLCH hue and chroma and pick a new lightness: start at the background's OKLCH lightness and step by 0.02 toward the readable side (lighter on a dark background, darker on a light one) until the contrast is at least 4.5 (stop at L 0 or 1). Reduce chroma as needed to stay inside sRGB. This gives the closest shade of the same colour that reads well, so a pale yellow on white becomes a dark olive-yellow, not black.

Highlighter strokes stored pre-mixed with the paper (`stored = base*(1-share) + paper*share`, per channel) are un-mixed with the authored paper and re-mixed with the displayed paper at the same share (`remix`).

[tools/palette.mjs](tools/palette.mjs) is the reference (`contrast`, `luminance`, `toOklch`, `fromOklch`, `adapt`, `remix`). Apps copy it (JS) or port it (other languages) and must pass every case in [tools/palette-vectors.json](tools/palette-vectors.json).

## Checking

```sh
python3 tools/check-palette.py <app-dir>          # exit 1 lists each failure with its measured ratio
python3 tools/check-palette.py --template         # print the default palette
```

Each app's own tests also cover: its stylesheet or theme matches the palette; the adaptation passes the shared vectors; text and strokes render correctly in light and dark (screenshots or pixel checks).
