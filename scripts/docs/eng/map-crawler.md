title: Map crawler
summary: scripts/crawl_map.py crawls the three sites and Substack into map/graph.json, splitting body links from navigation, keeping a node per page, post, repo, thread and tag, marking cited repositories and tying copies of one piece.
order: 50
labels: map, crawler, graph
owner: Stefan Coetzee
reviewed: 2026-12-25
review_by: 2027-03-25
type: reference
created: 2026-10-09
updated: 2026-12-26
---
`scripts/crawl_map.py` builds `map/graph.json`, the data behind the [second brain](/map/) and the front page of [Inside](/inside/). It runs in the deploy job on every push and on the Monday schedule, and by hand.

```bash
python3 scripts/crawl_map.py map/graph.json
```

## What it crawls

1. Every URL in the `sitemap.xml` of machinebehavior.io, tychat.io and uncovertechtalent.com.
2. Substack posts from the archive API; the RSS feed if the API fails, plus the older posts of the previous snapshot, because the feed holds only the newest; the posts in the previous snapshot if both fail. The crawl report lists only the posts the archive or the feed named. A carried-forward post that now answers 404 or 410 was deleted and leaves the map, unless a page still links to it.
3. Each page once. A link target on the three sites that no sitemap lists becomes a node without being fetched, so a dead link stays on the map while a page links to it. Reddit threads and Grafana dashboards become nodes without being fetched. A GitHub repository is fetched once, for its description only; its links are not followed.

## What counts as a page

- On the three sites only an address that ends in `/` or `.html` is a page (`/index.html` becomes `/`). Files are not: the Markdown twins (`index.html.md`), `.jsonl`, `.yml`, images and fonts never become nodes.
- An old machinebehavior.io address listed as a `from` in `site/redirects.yml` stands for its `to` page, in links read from pages and in links carried forward from the previous graph. The old address is never a node of its own, and its links count for the page it moved to. Only exact entries map; a prefix rule at the edge does not.

## What it records per node

| Field | Source, in order of preference |
|---|---|
| `title` | `og:title`, else `<title>`, with the site name stripped |
| `kind` | `page`, `doc` (pages under `/inside/docs/`), `service` (pages under `/inside/services/<id>/`), `topic` (the hubs under `/topics/`), `tag`, `substack`, `github`, `reddit`, `dashboard` (public Grafana dashboards linked from a crawled page) |
| `desc` | `og:description` or meta description; "Originally published at" boilerplate stripped; 300 characters at most; a description shared by three or more nodes counts as a site default and is dropped |
| `date` | `article:published_time`, a `<time datetime>`, the date in a machinebehavior.io header, the sitemap `lastmod`, the Substack post date, the previous snapshot |
| `space`, `tags` | Docs pages only: the `docs-space` meta and the `article:tag` metas written from front matter |
| `cited` | `true` on a GitHub repository of an account other than the owner's (`uncovertechtalent` and `uncovertechtalent-git`, `OWN_GITHUB` in the script, compared without case); absent on every other node. The map draws these as rings, under "Cited repositories" |
| `same_as` | On a copy of a piece only: the address of the piece's canonical copy (see below) |
| `x`, `y` | Not written by the crawler: the deploy job adds the layout afterwards (see below) |

## Links

- **body**: links inside the page content.
- **nav**: links in the site's own frame. On machinebehavior.io that is everything between the `mb:bar` markers (skip link, top bar with the brand link and the CTO button, the demo strip with "Access model" and "Five-minute tour" on Inside pages) and the `mb:foot` markers, plus `header.mb-bar`, `aside.mb-demo` and `p.page-note` (the repository note under a docs page) by name for a page without the markers. On every site: `<nav>`, `<footer>`, and a `<header>` that holds a `<nav>`, has the class `site-header`, or has fewer than 12 words. A tag index link and a tag page's "all posts" link count as navigation. Docs, service and CTO powersuit pages record no nav links at all.
- **tree**: a docs or service page's `<link rel="up">` to its parent page, so the documentation tree and the catalog appear in the graph.

A dashboard node is not fetched: a Grafana page needs JavaScript to show its title. Its title is the link text used most often on the crawled pages, with generic texts such as "open" skipped.

## Copies of one piece

A piece published on two hosts, such as a blog post and its Substack copy, is one piece with two addresses. The crawler ties them by title: pages, docs and Substack posts whose titles match (case and spacing aside) and have three words or more, on two or more hosts, form a group. One copy of the group is the canonical copy, and every other copy gets `same_as` with its address.

1. **The canonical link decides.** The crawler reads the `<link rel="canonical">` of every page it fetches. When a copy's canonical link names another copy of the same group, that copy is the canonical one. The blog posts of the "Running the golem" series name their Substack copy ([ADR-0046](doc:eng/adr-0046-articles-index-lists-pieces-elsewhere)), and so do three research pages of this site, so for those pieces the Substack post is the canonical copy. A page whose canonical link names itself says nothing. A page the crawl could not read keeps the copy the previous snapshot tied it to, so the tie does not flip between two crawls, unless a copy it could read names another canonical copy.
2. **Otherwise the host rank decides.** When no copy names another, the canonical copy is the one on the host ranked first: machinebehavior.io, then uncovertechtalent.com, tychat.io, and Substack (`COPY_RANK`).

The rule is kept narrow on purpose. A group is left out when one host holds the title twice, when its copies name two different canonical copies, or, under the host rank only, when the copy it picks carries a later date than another copy. The map draws a dotted line from each copy to the canonical copy, and the preview card of a copy lists the other addresses.

## Layout

`scripts/layout_map.cjs` writes `x` and `y` into every node, with the force settings of the map page (navigation links left out, copies pulled to their canonical copy). The deploy job runs it on the picked graph after the map guard, so the deployed `graph.json` carries the layout and the page draws its first picture at once; the committed snapshot has none. The same input gives the same output. A failed run writes nothing, and without `x` and `y` the page computes the same layout itself before its first picture. `scripts/test_layout_map.mjs` tests it.

```bash
node scripts/layout_map.cjs map/graph.json
```

## Guards

- Pages that answer with something other than HTML are dropped (Hugo tag pages without a template served RSS).
- A page that fails to load keeps its outgoing links from the previous snapshot, after the same page and old-address rules, so an older graph cannot bring a file or an old address back. A carried body link to a target that this crawl found in a frame block (outside its `<nav>` and `<footer>`) is carried as navigation, because an older graph still holds the frame links as content.
- Tag pages with no content links are dropped.
- `scripts/test_crawl_map.py` runs the crawler over a small fake site (`urlopen` replaced, no network) in the Script tests job: frame links, content links, file targets, old addresses, the carry-forward, cited repositories, and copies.
- The deploy job seeds the crawl with the newer of the committed snapshot and the live graph. `--report=<file>` writes what the crawl could read: the sitemaps read and the pages they list, the Substack posts the archive or feed named (and which of the two), the pages that answered 404 or 410, and the pages that failed to load. The deploy keeps the baseline when the crawl loses an address that report cannot explain, when a sitemap failed, or when a site lost more than 10% and more than two pages at once, and the map guard blocks a deploy that would lose an unexplained address or take the map back in time. See [Deploy pipeline](doc:eng/deploy-pipeline) and [ADR-0064](doc:eng/adr-0064-map-guard-compares-addresses).
