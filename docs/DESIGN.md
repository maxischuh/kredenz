# Mobile experience

Kredenz is a phone-first web app with a native [iPhone app](IOS.md) beside it. Both share the type, colors and tone described here; the iPhone app puts them into Apple's own tab bar, sheets, menus and gestures. Kredenz uses real household data and [localized labels](I18N.md) throughout.

## Brand

Kredenz reads like a food magazine and behaves like a native app: editorial headlines and spacing, quiet controls and native touch behaviour.

| Role | Value | Use |
| --- | --- | --- |
| Story headlines and nameplate | Federo, capitals | Kredenz, the lead story, a recipe page and the Discover card; nothing else |
| Headlines | EB Garamond SemiBold | Page titles from 38 px, list headlines 24 px, day and step numbers |
| Quiet text | EB Garamond Italic | Sections inside a page, standfirsts, notes, captions and small print from 16 px |
| Cooking text | EB Garamond | Steps 21 px, with times and quantities in bold |
| Interface | Figtree | Body 17 px, labels 13-15 px, kickers 12 px bold capitals with wide spacing |
| Background | `#FEF2F2` | Pages and the navigation bar; `#FFFFFF` for grouped lists, fields and vote buttons |
| Text | `#7C2D12` | Headlines and copy; `#86574A` for secondary text |
| Accent | `#F97316` | Small shapes: current icon, logo, ticks (on the shopping list in the color of the buyer), progress, the default avatar and the Yes choice |
| Accent tint | `#FDD8BE` | Main buttons and notices, with text in the text color |
| Dark accent | `#A84D0D` | Kickers, tappable text, ingredient quantities and step numbers |

- Bold headlines play against light italics. Two neighboring lines never share both weight and style.
- Federo, EB Garamond and Figtree are open-source fonts.
- The accent colors shapes, never text on the background (2.6:1).
- The bowl and the word Kredenz form a centered nameplate above a thin rule. Page titles are larger and left-aligned, so the two never look alike.
- The logo is a brush-drawn bowl with an open rim and three lines of steam: accent orange in the header, filled with accent and accent tint on the app icon. `frontend/design/icons/brush/build.py` draws it and writes `BrandMark.tsx` and `public/icon.svg`; `render.cjs` next to it renders the PNGs. The same bowl stands in for a missing photo and marks the start of cooking, in the web app and the iPhone app. All other icons are thin line icons.
- The library opens with a lead story. All other recipes are headlines with a small picture on the right and only the known facts. A recipe opens like a feature: edge-to-edge picture, kicker, centered headline, italic standfirst, facts.
- Time, energy and protein score stand in three equal columns without boxes. The score wears its band color as a capsule.
- Rules and space separate content. A dark rule opens a recipe section; light rules separate rows and start at the text beside a tick.
- Settings, users and similar choices are grouped lists: label left, value right.
- Every dropdown and date field is the same bordered field with the same chevron, also in settings, filters and plan choices. Only its width depends on the place. phone.spec.ts checks this.
- Corners come from one scale: 10 px for small pictures and fields, 16 px for large pictures, groups, notices and sheets, capsules for buttons. Ticks, avatars and vote buttons are circles. Nothing casts a shadow. avatar.spec.ts checks this.
- Touching a row tints it from edge to edge; touching a button dims it. The current tab has a colored icon and never a shape behind it.
- On a desktop, the current section has an orange line under its name instead of a colored icon.
- The navigation bar is 94% opaque over a blur, the least that keeps its labels readable over dark photos.
- Dark mode uses its own darker shades: `#341308` for pages and `#451A0B` for surfaces.
- Protein bands, errors and avatar colors other than the default orange carry meaning and stay outside the brand colors.
- Fonts come from the `@fontsource` packages (OFL-1.1). They are served by Kredenz and stored with the offline shell; no page contacts a font service.

## Screens

Four destinations keep the main task within thumb reach. The header shows only the avatar at the top right; the username is its accessible name and tooltip. It opens settings, which contain user switching, the avatar, household choice and language. The avatar is the initial on one of eight colors or an uploaded picture. The color also marks a person's purchases, so it stays available next to a picture and nobody in a household can choose a color that is in use. New members get the first free one. The personal user picker and administration page use the same typography and controls. System information lives with settings and the user picker. Every page ends with a thin rule and the version; before the final release a small italic β in EB Garamond follows it.

The page scrolls inside `.app-scroll`, not in the document, so the navigation stays still in the home screen app and in Safari. The navigation is a full-width bar at the bottom edge. An orange icon and a lighter label mark the current item, without a shape behind it. Its items never change size, weight or position when pressed or selected. Library and shopping keep their scroll position; tapping the active tab returns to the top.

From 48rem width and 30rem height the tab bar becomes part of the header: nameplate on the left, the four destinations as words in the middle, the avatar on the right. The header stays in place while the page scrolls. Every view uses the same page width (`--page`, 56rem) and `.app-scroll` always reserves the space of the scrollbar, so nothing moves sideways between views. Discover shows its photo across the page below the header. Phones in landscape are too low for this and keep the tab bar. The start page, settings and administration use two equal columns there: the question, the person or the household on the left, the choices on the right; the forms of administration fit in one line. `desktop.spec.ts` checks the positions with visible scrollbars.

- **Discover** answers one question: does this week still need me? If it is set, it says so and leads to the plan. Otherwise it opens on the next card. Show a large photo or neutral placeholder, title, emojis, timing and available nutrition. The heading names the type of dish and the range of cards left, never a total such as "15 of 100". Tap for pinned details, including active and total time. The next dish waits darkened behind the card, so a swipe never uncovers the bare page. Swipe left, right, up or down for No, Yes, Favourite or Maybe. Each choice has a button. Allow undo while voting is open. The magnifier opens the search for a certain dish in a sheet of fixed height, so results never move the field; tapping a dish unfolds its details in place. Afterwards show one headline, one main button and the matches as small pictures under their type with "3 of 7". A person's own choices are folded away below.
- **Week** shows all seven days, including gaps. Open a meal for diners and actions. Cooking and consumption belong to confirmed meals. Keep conflicts, thaw reminders and leftover safety notices visible outside the meal controls. Move unlocked draft meals using the grip or its day picker. Moving preserves other meals on the target day. Undo applies to the last saved move at the same revision. A filled week still needs explicit confirmation.
- **Shopping** leads with shared quantities, checkmarks, progress and connection state. Keep stale data and conflicts visible. Open a row for sources, stock and packaging. Store selection and recalculation live in list options. The tools menu leads to mapping, inventory, components and stores. A completed list can still have local changes awaiting sync.
- **Week** reacts at once and saves behind the scenes. Holding a meal lifts it from anywhere on its row, a quick swipe scrolls, and the grip lifts immediately. The page scrolls along at its edges. The meals trade places and glide there. Tapping the grip offers the days in a sheet, for keyboards and small hands. Results such as conflicts stand below the days, and the undo message lies over the page.
- **Library** leads with photos and titles. Search has the full width, with type, cuisine and time in one row below. Earlier results stay until the new ones arrive, and the lead story gives way to a plain list. Open a recipe for ingredients, instructions, source details and nutrition correction. Time, energy and protein score share one row of equal columns on cards, in Discover and on the recipe; the score carries its band color from [NUTRITION.md](NUTRITION.md), and missing values show a dash. Ingredient quantities and units stand out in their own column; times and temperatures stand out in the steps. The portion stepper converts displayed quantities only and says so; ticks are not saved. Lines without a clear leading quantity stay as written. Show missing or uncertain data and review warnings. Keep original recipe text in its source language.

Synthetic card · Spicy Peanut Tofu Bowl 🌶️ 🥜 🌱 · 580 kcal · 42 g protein · 14 g fibre · 61 g carbohydrates · protein score 0.72 · 15 minutes active, 30 minutes total.

Background work never moves content. Connection, waiting entries and questions have a fixed place: the status line on the shopping list, an icon beside the avatar elsewhere, with a dot if something needs an answer. Details open in a sheet. steady.spec.ts records every frame of a slow, failing and lost connection and allows no change in position or height.

Use native dialogs with a pull handle, visible close control and Escape support for short choices and read-only details. Keep editable forms on the page. Support keyboard navigation, large cooking controls, reduced motion and text alongside colors. Check both languages, light and dark appearances and widths down to 320 CSS pixels.
