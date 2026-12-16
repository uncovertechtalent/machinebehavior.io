title: ADR-0058: The Inside landing page gets a dark game theme, and every seat a character sheet
summary: The landing page /inside/ alone gets data-mb-theme="game": dark tokens, pixel-notched frames, and a sheet per seat with a pixel portrait (one face, a made-up hat per seat), a level that is the seat's done count and nothing else, a bar per count, and the seat's machinery and gates from the seats file as its kit and checks. Every word stays in the HTML, the pane grammar keeps its order, and the other Inside pages keep the intranet theme until each moves.
parent: decision-log
order: 58
adr: 58
status: accepted
created: 2026-12-14
labels: adr, decision, design-system, inside, seats, generated-pages, accessibility
owner: Stefan Coetzee
reviewed: 2026-12-14
review_by: 2027-03-14
type: explanation
---
## Context

On 2026-12-14 Stefan Coetzee asked for the sites to feel like games, for the readers who play strategy games, with the menu depth of the large ones: layered panels, a character sheet per seat, a tree of the work, a quest log. The look, the layout and the names were to be our own, with no copy of any game's interface, and the copy was to deflate rather than borrow gravitas. He approved a mockup the same day: Inside drawn as the hub of a game, with a roster of the seven seats, a sheet per seat, an errand book for the board, a build tree for the ledger, a till for the money, the services as buildings on a map, and a workbench for the publisher's pipeline. This record covers the first slice, the landing page; each further screen is its own change.

Inside is light by two records: [ADR-0035](doc:eng/adr-0035-intranet-theme-on-every-inside-page) sets the intranet theme on every page under /inside/, and [ADR-0042](doc:eng/adr-0042-one-light-scheme) gives the site one light scheme, with the map's canvas as the dark exception ([ADR-0043](doc:eng/adr-0043-map-draws-on-a-dark-canvas)). Most readers of the site are language models, so a picture that holds the words, a canvas or a script that writes the text, would hide the page from them.

## Decision

**One page, one theme.** `design/tokens.css` gains a third theme, `game`: a warm near-black ground, plum panels, light text, and butter, mint, coral and sky for the accent and the status colours. `scripts/site_chrome.py` sets it on the exact URL `/inside/` and nowhere else, so the sub-pages of Inside keep the intranet theme until each moves as its own change. The fonts stay the site's own; a pixel typeface would be a file fetched from outside the repository first, so it waits for its own change. On the theme's surfaces the text tokens reach 11.6:1, 8.4:1 and 5.6:1 at the lowest (the dim text on the hover surface) and the status colours 5.9:1 or more (WCAG 2.2 AA). Measured on the page in a browser on 2026-12-14, as ADR-0035 did, every visible text element against its painted background with every panel open: 1,369 elements at 1280 px and 1,358 at 375 px, none below its threshold, the lowest 5.9:1 (the coral text of the blocked pills). This replaces the landing page's part of ADR-0035, and its light Grafana frames there, and is a second exception to ADR-0042, beside the map's canvas.

**Pixel frames, drawn in CSS.** A card or a panel on the page has a frame of four flat box-shadows, one per side, so its corners stay notched like a sprite's; the rounded corners go. The page's own `<style>` holds these rules in one block, after the layout rules they adjust; every rule in it applies only under `data-mb-theme="game"`, so the page falls back to the intranet look if the theme entry goes, and the rules name no colour outside the tokens. This replaces the look of the folder tabs and the panel that [ADR-0036](doc:eng/adr-0036-inside-seat-tabs-as-folder-tabs) set, on the landing page: the folder join stays, the rounded corner and the blue outline go.

**A sheet per seat.** `scripts/build_inside_seats.py` adds, from data it already reads:

- a pixel portrait per seat: one 16 by 16 face for every seat, since one person holds them all today, and a hat per seat (a paper hat, a hard hat, a green visor, a headset, a flat cap, a party hat, reading glasses and a pencil), drawn once in a hidden SVG sprite at the top of the block and shown on the tab, on the chief executive's roll-up tile, and in the panel head. The portrait is decorative and hidden from a screen reader. Its 21 colours (skin, hair, shirt and the hats) are a fixed data palette, `PIXELS` in the generator, written as SVG fills in the sprite and outside the tokens, as [ADR-0025](doc:eng/adr-0025-one-design-system) allows the map for its canvas colours: a picture keeps its colours in every theme, so a token would add a name and no choice. The seats line says the hats are made up, and a seat with no hat gets the bare face;
- a level in the panel head and on the roll-up tile, which is the seat's done count in the cockpit's window and nothing else, as the page says;
- a bar under each of the four counts, scaled to the largest of them; the number stays the text;
- the seat's machinery as its kit and its gates as the checks it carries, each check with the place it runs, from `inside/masthead/seats.json`.

**The pane grammar keeps its order.** The kit and the checks are generated blocks at the start of the tools band, before the seat's own slot, which stays last. The bands keep the order of [ADR-0049](doc:eng/adr-0049-seat-pane-grammar): signal, queue, state, tools. This replaces the sentence of ADR-0049 that the tools band is the seat's own slot alone.

**Every word stays in the HTML.** The tabs stay a list of links with every dashboard in the markup, and `inside/seat-tabs.js` is unchanged, so a reader without a script, a crawler or a language model gets every seat and every word. The markdown twin of the page (`/inside/index.html.md`) carries the new text: the levels, the hats, the kit and the checks.

**The Grafana frames follow the page.** `inside/dashboards.js` asks Grafana for its dark theme on a page in the game theme and for its light theme everywhere else, so a frame matches the page around it as ADR-0035 set.

## Consequences

The landing page reads as the hub of a game while its data, its order and its words stay as they were; the sheet adds the kit and the checks, which until now were on the masthead page only. Visitors who move from the landing page to a sub-page go from dark to light until those pages move; each move is one change to `THEMED_PAGES` plus a check of its page styles. A new seat gets the bare face until it has a hat in `HATS`. The level counts only what the cockpit keeps, the done items of the last 14 days, so a seat's level can fall; the page says what a level is wherever it shows one. The social preview image still shows the page before this change until it is taken again.

The further screens of the approved mockup, each its own change: the errand book (the board), the build tree (the house ledger by area, parts nested under their parent records), the till (the finops screen, which shows no figure of its own and opens the public dashboard), the grounds (the services as buildings, with lights from the records), and the workbench (the publishing pipeline).
