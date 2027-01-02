# Computer layout

How an app is laid out on a computer (the wide layout): the sidebar and its navigator, the pane on the right, adding things, and how menus and windows behave. Settled with the owner on 2026-12-27 from a clickable mockup of CalMind, and built there first. Phone layouts are not covered here. The text sizes below hold in every app at once. The rest of the layout reaches another app when the owner asks for it there.

## Sidebar

Top to bottom: the app's name, search, one button per section, a thin rule, then the navigator.

- The name, search and section buttons stay put. Only the navigator scrolls.
- What is shown or hidden (calendars, folders) is chosen in the rainbow menu in the top bar, the same menu the phone has. Lists of tick boxes do not go in the sidebar.
- The rainbow menu ends with the rows that manage what it lists.

## Navigator

The space under the section buttons is a map of the section that is open. It lists real things to go to. It is never a smaller copy of the main view: a mini month beside a month grid was drawn and rejected.

- **A page of folders, sections and items:** each shown folder with its sections and their open counts. Clicking one scrolls the page to it. The section in view is highlighted as the page scrolls.
- **A calendar:** the events ahead, each with its colour, title and day. Grouped by week (This week, Next week, Later in the month, then a group per month, then each repeating event once with its next day) or by calendar. Clicking one moves the calendar to that day, opens the event for editing and marks every showing of it.
- **Notes:** folders, their sections, and the note titles inside a section that is opened. Clicking a title opens the note; the open note is highlighted.
- A section with nothing to map leaves the space empty.

Rules for every navigator:

- A heading (a folder, a group of events) is a fold arrow, a colour square, the name and a count. Clicking the name goes there; only the arrow folds. Rows under it step in as [lists.md](lists.md) says: the name 30 right of the arrow, a row's words 6 further, 6 more a level down.
- It follows what is shown: something hidden in the rainbow menu is not listed, and a partner's shared things are listed when the page shows them.
- It has its own fold arrows, remembered on that device. Folding there does not fold the page. Going to something folded on the page unfolds it there.
- The row that is open or in view is highlighted (the selected fill, semibold) and scrolled into view in the navigator. A count of 0 is not drawn. Long names end in "…".
- After a click the clicked row stays highlighted until the reader scrolls, even when the page is too short to bring it to the top.
- Clicking a row never hides anything. It moves, opens or highlights, and focus stays on the row. A typed search gives way to what was clicked.
- A choice of grouping is a pair of icons centred above the list, each with a tooltip and a name for screen readers. The chosen one is drawn in the accent colour. The choice is remembered on that device.
- Rows that open to more (a section's notes) start closed, and open for the thing on screen.

Building one:

- Which row is in view changes on every scroll. Keep it outside the page's own state, so scrolling redraws two rows of the navigator and nothing of the page. Test that.
- Measure where things stand when asked. A size-change callback does not fire for a block that only moved.
- A row's fill and its focus ring go on the same element, with the ring inside the row. Split over two stacked elements, the two curves fail the round check.
- A row's button runs the whole row, with its fold arrow laid over it: a ring that starts at the words cuts them.

## Text sizes on a computer

One set of sizes for the sidebar of every app (the owner, 2026-12-29: MindSuite shows the apps side by side, so any difference is seen at once).

| Text | Size |
| --- | --- |
| The app's name at the top | 18 |
| A sidebar row: a section of the app, a folder, an account, a date; a navigator heading | 17 |
| A row under another row: a section under its folder, an item in the navigator | 16, regular weight |
| Counts, amounts and days at the edge of a row, small gray headings, the search field, a sidebar's buttons | 14 |
| Folder, section and item in a list | [lists.md](lists.md): 19, 18 and 17, or 16 in CalMind |

- The sizes live in one shared file (MindSuite: `sidebartext.ts`), never typed into an app. A size changes there, for all of them.
- When a shared look changes in one app, change it in every app that has it, in the same work. Never add an option that only one app turns on. If an app has to wait, tell the owner which one and why.
- Sidebar text was 14 and read as too small beside 17 px lists. A navigator row is the size of a list item, so an event in the navigator and a reminder in the list read as the same kind of thing.

## Pane on the right

Cards, top to bottom:

1. **Add**, for the open section's kind of thing.
2. **The day's summary:** the selected day on a calendar, Today on a list of reminders, Recently edited for notes.
3. **Editing**, only while something is open, under the summary.

- There is no "Coming up" card. What is ahead is the navigator's job.
- Opening an item never moves the summary out from under the pointer. In a short window the editor scrolls inside its own card.
- The editor's card starts at the same place whatever form is open and while a form grows: a control that was just clicked never moves from under the pointer.

## A month on a computer

- The wheel rolls the month one week at a time, so the grid can start on any week, and a held scroll keeps rolling. The title names the month most of the showing days belong to.
- The arrows, the arrow keys and Today move by month and snap to that month's own weeks.
- Rolling changes no selection, and clicking a day that is showing never moves the grid.

## Adding and defaults

- The Add card starts on the default list or calendar. It does not follow the part of the page in view.
- Its destination control lists every place the thing can go, for a one-off choice. The default carries a gold "Default" tag, and the last row is "Change the default…".
- Defaults are set in one place, the manage window, at the top of their column. Show the default a new item would really get, never a dash for "not set".
- Choosing a new default also resets the Add card to it.

## One manage window

Things that are managed together get one window, however many menu rows lead to it. CalMind's "Manage reminders…" and "Manage calendars…" both open "Reminders and calendars": one column each on a wide window, stacked when narrow, each starting with its default. The window opens with focus on the column that was asked for.

- Side by side, each column scrolls on its own. Stacked, the window is one scroll, opened at the column that was asked for. The heading and Done stay put either way.
- One thing is open inside it at a time: a row's colours, a row's menu, or a name being typed.
- What is changed in it shows at once in the page and the navigator behind it.
- A name being typed is kept by every way out of its field but Escape: Enter, another control, Done, the cross, a click outside. A name that is refused keeps the window open, which says why.
- Changing only the capitals of a name is a rename like any other: a name does not clash with itself.
- When the only thing a page was showing is deleted, the page goes back to All, never to a blank page. What someone hid on purpose stays hidden.
- Only the action itself saves such a change (the delete, the add). A window that is just open saves nothing: left open on one device, it would undo a choice made on another.
- The reason a name was refused stands beside Done, under the part that scrolls, so it is always in sight.

## Menus and windows

These were found by testing the mockup and then the build. They apply to every menu, list and window.

- **Escape** closes the innermost open thing and nothing else: a list first, then the window it is in.
- **Focus** returns to the control that opened a menu or window when it closes. No keyboard action leaves focus nowhere: when the control that was used goes away, focus moves to the nearest thing that stands for it.
- **Tab** after opening a menu goes into it next. Tab stays inside an open window. A control hidden behind a menu or window is never a stop.
- **A double-click** never acts on something that only came under the pointer because the first click opened or closed something. A real double-click on one control still counts twice.
- **The backdrop** closes a window only when the press and the release are both on it. Dragging out of the window, as when selecting text, does not close it.
- **Clicking elsewhere**, or moving focus elsewhere, closes an open menu or list. It does not close a window.
- **Using a control never moves the view:** a window keeps its own scroll position, and opening a list with the mouse does not scroll the page.
- **A delete that takes two presses** is armed for one second press. That press disarms it even when the delete is refused, and so do 2.5 seconds or a press elsewhere. A key held down never confirms.
- **A menu inside a list** lies over everything under it, text included, and opens upward near the end of its column. Test it by clicking the middle of every option on the last rows: a covered option looks fine and does nothing.
- **Long names** wrap even with no spaces in them, and never push a tag or button out of the row.
- A tick box in a menu has a role, a checked state and a name that says what it shows.

Building them with React Native:

- On the web a `Modal` neither answers Escape nor holds Tab until its own fade has ended. Open it with no animation, fade the backdrop with CSS, and listen for Escape from the first frame.
- iOS shows no second `Modal` while one is still leaving. A menu row that opens a window waits for the menu's `onDismiss`.
- On the web a `Pressable` is a Tab stop even with `accessible={false}`, and a Modal gives focus to the first thing that takes it. Make the backdrop a plain element that stands beside the card, not around it.
- What is stacked on top counts only among sisters. To raise a row's menu over the text below the list, raise the list too.
- A flexible text needs `minWidth: 0` to wrap a word longer than its box.
- On a phone the keyboard covers the lower half of a window. Give the view that scrolls `automaticallyAdjustKeyboardInsets` and `keyboardShouldPersistTaps="handled"`. No browser test shows this: type in the lowest field on a simulator.
- Draw the window high in the tree, beside the page, so it stays open when the button or the layout that opened it is drawn again.

## Mockups

- A layout change is drawn first as a clickable mockup with made-up data, and the owner settles it there before app code changes.
- The mockup is tested like a page: its click paths, the keyboard, a narrow window, and rounded outlines at each display scale.
- What was settled is written down as a spec with the owner's words. When reading the code shows the app already does something, or that a file is shared with other apps, the spec is corrected and the difference is told to the owner.
