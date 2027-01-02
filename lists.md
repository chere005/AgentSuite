# List layout

How a page of folders, sections and items is laid out, in every app. Settled with the owner on 2026-12-23 from before and after mockups of the MindSuite list pages.

## Indents

Each level sits one small step inside the one above it. An item never starts to the left of its section's name.

Distances are CSS pixels at the default text size, measured from the folder's arrow center.

| Part | Position |
| --- | --- |
| Section arrow, center | 9 right of the folder arrow |
| Section name, left edge | 12 right of its own arrow |
| Item name, left edge | 6 right of the section name |
| Item circle or dot, center | exactly under the section arrow |

- With a color dot between a heading's arrow and its name, the dot's center is 15 to 16 right of the arrow and the name starts 26 to 30 right of it. Items still start 6 right of the name.
- A hidden control, such as a drag grip, never takes up space that pushes a heading or an item in.
- Long folder and section names wrap to a second line before they are cut, and never push the buttons beside them off the screen. A folder's pill keeps the corner radius of one line when it grows, so round corners never cut letters.
- Subitems step in from their parent item by the project's own amount.

## Text

Folder, section and item step down by a size or two, so the order reads without big jumps.

| | Folder | Section | Item |
| --- | --- | --- | --- |
| Computer | 19 | 18 | 17 |
| Computer, CalMind | 19 | 18 | 16 |
| Phone | 20 | 19 | 18 |

- CalMind's computer layout sets items at 16 (the owner, 2026-12-27: at 17 its rows read as too big). Its phone layout and the other apps keep the sizes above.
- Folder and section names are semibold; item names are regular weight.
- A sidebar and its navigator follow [wide.md](wide.md). Other side panels and dense lists may use smaller text, but a heading is still never smaller than its items unless it is a quiet gray label.

## Circles and boxes

- A circle that marks an item done or picked is 16 across with a 2 px outline, on a computer and a phone alike, whatever the words beside it. It scales with the text setting.
- That size is written once, in MindSuite's `packages/mind-core/src/checkcircle.json`, with the tick. Every app draws its circles from it, and a site page from a pinned copy. Never type a circle's size in an app or a test: an app decides only where the circle stands and how far its target reaches.
- Its middle matches the middle of the capital letters, not the middle of the line box, which is about half a pixel lower. Measure it on the rendered page.
- Level a circle with the capitals on each platform by its own measure: iOS sets them higher in the line than a browser does, so check in the simulator too.
- A square tick box in a checklist is 15 beside 18 px text.
- Only the drawing shrinks. The area that takes a tap stays as large as it was, and neighboring areas do not overlap.
- Exception: a circle that selects several rows for a bulk action (AcctMind) keeps the size it had (18 px in Budget, 16 in Transactions) and is centered top to bottom on its whole row, second line included.
- Large circles that are themselves the page's buttons, such as CalMind's daily habit ticks, keep their size.
