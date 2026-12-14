#!/usr/bin/env python3
"""The chrome of every page on machinebehavior.io, from one navigation source: site/nav.yml.

One function, apply(html, rel), writes the managed blocks of a page:

    <!-- mb:head -->    stylesheets of the design system, the licence link and the JSON-LD BreadcrumbList, before </head>
    <!-- mb:bar -->     skip link, the top bar (brand, sections, search) and, on Inside and Docs app pages, the demo banner
    <!-- mb:crumbs -->  the visible breadcrumbs
    <!-- mb:side -->    the section sidebar (sections listed in SIDEBARS)
    <!-- mb:foot -->    the footer: conformity line, licence line, page source and history, report an issue, legal links

It also sets the theme attribute on <html>: every page under /inside/ (Inside and Docs) gets data-mb-theme="intranet",
the light intranet theme of the design system (ADR-0034, ADR-0035); every page under /research/ gets data-mb-theme="paper",
the paper theme (ADR-0039, ADR-0047), and so does the front page (ADR-0041); the Inside landing page /inside/ itself
gets data-mb-theme="game", the dark game theme (ADR-0058); every other page loses it.

Each block sits between <!-- mb:NAME --> and <!-- /mb:NAME -->. A page that has the markers keeps them where they are;
a page without them gets them at fixed anchors (after <body>, at the top of <div class="sheet"> or <main>, before
</body>). Everything outside the markers is page content and stays as written, except the old chrome this replaces
(the research menu <nav class="nav">, the Inside bar and banner, the old conformity line), which apply() removes.

Generators (build_docs.py, build_inside.py, slips_page.py, build_hubs.py) call apply() before they write a page. This
script, run on its own, applies the chrome to every page in the repository, so pages written by generators outside
this repository (the gate's /conformity/, the definition at /conformity/standard/) get it too; the deploy job runs
it again before the upload.

    python3 scripts/site_chrome.py           write every page, then print the report
    python3 scripts/site_chrome.py --check   write nothing; exit 1 when a page differs, a page is outside the tree,
                                             or a page in the tree is missing from sitemap.xml
    python3 scripts/site_chrome.py --deploy  the deploy job: also write /conformity/, which the gate rewrites on every run
Stdlib only.
"""
import html, json, re, sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mini_yaml  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NAV_FILE = ROOT / 'site' / 'nav.yml'

SIDEBARS = {'research', 'red-team', 'conformity', 'inside', 'topics', 'aieo', 'cto'}  # sections whose pages carry the section sidebar
TOPICS_FILE = ROOT / 'site' / 'topics.yml'
POWERSUIT_JSON = ROOT / 'cto-powersuit' / 'modules.json'  # areas and plugin pages, written by scripts/build_powersuit.py
SKIP_DIRS = ('.', 'scripts/', 'bench/', 'predictions/', 'node_modules/', 'vendor/', 'fonts/', 'site/', 'design/')
NOT_FOUND = '404.html'     # not in the tree: bar, crumbs (Home, Not found) and footer only
THEMED = (('/inside/', 'intranet'), ('/research/', 'paper'))  # URL prefix, data-mb-theme on <html> (ADR-0035, ADR-0039, ADR-0047)
THEMED_PAGES = {'/': 'paper', '/inside/': 'game'}  # exact URLs: the front page (ADR-0041), the Inside landing page (ADR-0058)
DEPLOY_ONLY = {'conformity/index.html'}  # rewritten by the gate on every run; the deploy job applies the chrome before upload

BLOCK_RE = re.compile(r'<!-- mb:(\w+) -->.*?<!-- /mb:\1 -->', re.S)
LEGACY = [
    re.compile(r'[ \t]*<!-- inside-bar:begin[^>]*-->.*?<!-- inside-bar:end -->\n?', re.S),
    re.compile(r'[ \t]*<!-- inside-banner:begin -->.*?<!-- inside-banner:end -->\n?', re.S),
    re.compile(r'[ \t]*<header class="ib">.*?</header>\n?', re.S),
    re.compile(r'[ \t]*<aside class="ib-demo".*?</aside>\n?', re.S),
    re.compile(r'[ \t]*<nav class="nav">.*?</nav>\n?', re.S),
    re.compile(r'[ \t]*<nav class="crumbs" aria-label="Breadcrumb">.*?</nav>\n?', re.S),
    re.compile(r'[ \t]*<p class="conf mono" data-conformity>.*?</p>\n?', re.S),
    re.compile(r'[ \t]*<script src="/conformity/footer\.js" defer></script>\n?'),
    re.compile(r'[ \t]*<script src="/inside/bar\.js" defer></script>\n?'),
    re.compile(r'[ \t]*<link rel="stylesheet" href="/inside/bar\.css">\n?'),
]


def esc(s):
    return html.escape(str(s), quote=True)


# ---------- the tree ----------
class Node:
    def __init__(self, title, url=None, section=None, parent=None, group=False):
        self.title, self.url, self.section, self.parent, self.group = title, url, section, parent, group
        self.kids = []
        self.link = False  # a sidebar-only link (`link:` in site/nav.yml): not a page of this section, never indexed

    def add(self, node):
        node.parent = self
        self.kids.append(node)
        return node


class Tree:
    """site/nav.yml plus the pages the builds add (docs, services), indexed by URL."""

    def __init__(self):
        cfg = mini_yaml.load_file(NAV_FILE)
        self.site = cfg['site']
        self.base = self.site['base'].rstrip('/')
        self.repo = self.site['repo'].rstrip('/')
        self.legal = cfg.get('legal') or []
        self.licence = self.site['licence']  # required: every page states the licence of the site's own text (ADR-0055)
        self.bar = cfg.get('bar') or {}
        self.sections, self.by_url = [], {}
        self.home = None
        self.powersuit = None  # the powersuit node and its module list, when site/nav.yml has auto: powersuit
        for s in cfg['sections']:
            node = Node(s['title'], s['url'], s['key'])
            node.cfg = s
            if s['key'] == 'home':
                self.home = node
            self.sections.append(node)
            self._index(node)
            self._pages(node, s.get('pages') or [], s['key'])
            if s.get('auto'):
                self._auto(node, s['auto'])
        if self.home is None:
            raise SystemExit('site/nav.yml: no section with key home')
        # sidebar groups (ADR-0044): only at the top of a section, and an included section has none of its own, because a
        # group inside a group would put one accordion inside another with the same name
        keys = {s.section for s in self.sections}
        included = {g.cfg_page['include'] for s in self.sections for g in _groups(s) if g.cfg_page.get('include')}
        for s in self.sections:
            for g in _groups(s):
                inc = g.cfg_page.get('include')
                if inc and inc not in keys:
                    raise SystemExit(f'site/nav.yml: group {g.title!r} in {s.section} includes unknown section {inc!r}')
                if g.parent is not s:
                    raise SystemExit(f'site/nav.yml: group {g.title!r} in {s.section} sits inside another entry; groups belong at the top of a section')
                if s.section in included:
                    raise SystemExit(f'site/nav.yml: section {s.section} is included by another and cannot hold the group {g.title!r}')
                if bool(inc) == bool(g.kids) or (g.kids and (len(g.kids) != 1 or g.kids[0].link)):
                    raise SystemExit(f'site/nav.yml: group {g.title!r} in {s.section} holds one page, its index, or includes a section (ADR-0045)')
        for s in self.sections:
            for n in [s] + list(_all_under(s)):
                if _cfg(n).get('hub') is True:
                    if s.section != 'research':
                        raise SystemExit(f'site/nav.yml: {n.title!r} is a hub page in {s.section}; scripts/build_hubs.py writes them under research only')
                    if not _cfg(n).get('about') or not n.kids:
                        raise SystemExit(f'site/nav.yml: the index page {n.title!r} needs about, its one line, and pages to list')
                out = _cfg(n).get('elsewhere')
                if out is not None:
                    if _cfg(n).get('hub') is not True or _cfg(n).get('order') != 'newest':
                        raise SystemExit(f'site/nav.yml: {n.title!r} lists pieces elsewhere, so it must be a hub page with order newest')
                    for e in out:
                        bad = _elsewhere_problem(e)
                        if bad:
                            raise SystemExit(f'site/nav.yml: the piece {e.get("title")!r} listed elsewhere on {n.title!r}: {bad}')
                seq = _cfg(n).get('sequence')
                if seq is not None and (seq is not True or _cfg(n).get('order') is not None or not n.kids):
                    raise SystemExit(f'site/nav.yml: {n.title!r} has sequence {seq!r}; sequence is true, on a page with pages, '
                                     'and without order (its pages are read in the order written)')
                order = _cfg(n).get('order')
                if order is None:
                    continue
                if order != 'newest':
                    raise SystemExit(f'site/nav.yml: {n.title!r} has order {order!r}; the one order is newest')
                undated = [k.title for k in n.kids if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(_cfg(k).get('published', '')))]
                if undated:
                    raise SystemExit(f'site/nav.yml: {n.title!r} lists its pages newest first, so each needs published as YYYY-MM-DD; missing or malformed on {", ".join(undated)}')
        sm = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
        self.lastmod = {u[len(self.base):]: d for u, d in re.findall(r'<loc>([^<]+)</loc><lastmod>(\d{4}-\d{2}-\d{2})', sm)}

    def _index(self, node):
        if node.url and node.url not in self.by_url:
            self.by_url[node.url] = node

    def _pages(self, parent, items, section):
        for it in items:
            if 'group' in it:
                g = parent.add(Node(it['group'], None, section, group=True))
                g.cfg_page = it
                self._pages(g, it.get('pages') or [], section)
                continue
            if 'link' in it:
                parent.add(Node(it['link'], it['url'], section)).link = True
                continue
            node = parent.add(Node(it['title'], it['url'], section))
            node.cfg_page = it
            self._index(node)
            self._pages(node, it.get('pages') or [], section)
            if it.get('auto'):
                self._auto(node, it['auto'])

    def _auto(self, node, kind):
        if kind == 'docs':
            f = ROOT / 'inside' / 'docs' / 'tree.json'
            if not f.exists():
                return
            pages = json.loads(f.read_text(encoding='utf-8'))['pages']
            made = {node.url: node}
            for p in pages:  # parents come before their children in tree.json
                if p['u'] == node.url:
                    continue
                par = made.get(p.get('p') or node.url, node)
                made[p['u']] = par.add(Node(p['t'], p['u'], node.section))
                self._index(made[p['u']])
        elif kind == 'topics':
            for tp in mini_yaml.load_file(TOPICS_FILE)['topics']:
                self._index(node.add(Node(tp['title'], f'/topics/{tp["key"]}/', node.section)))
        elif kind == 'powersuit':
            if not POWERSUIT_JSON.exists():
                return
            data = json.loads(POWERSUIT_JSON.read_text(encoding='utf-8'))
            self.powersuit = (node, data)
            cfg = getattr(node, 'cfg_page', None) or {}
            if cfg.get('software'):  # the overview's version and licence come from the pinned release, never a second copy in site/nav.yml
                rel = data['release']
                node.cfg_page = dict(cfg, software=dict(cfg['software'], version=rel['version'], license=f"{rel['repo']}/blob/{rel['ref']}/LICENSE"))
            for p in data['pages']:
                kid = node.add(Node(p['title'], p['url'], node.section))
                kid.cfg_page = {'software': p['software']}
                self._index(kid)
        elif kind == 'services':
            f = ROOT / 'inside' / 'services' / 'services.json'
            if not f.exists():
                return
            for s in json.loads(f.read_text(encoding='utf-8'))['services']:
                self._index(node.add(Node(s['name'], s['url'], node.section)))
        else:
            raise SystemExit(f'site/nav.yml: unknown auto source {kind!r}')

    def section(self, key):
        return next((s for s in self.sections if s.section == key), None)

    def trail(self, node):
        """Home first, the page last; groups have no page and stay out."""
        out = []
        while node is not None:
            if not node.group and node.url:
                out.append(node)
            node = node.parent
        out.reverse()
        if not out or out[0] is not self.home:
            out.insert(0, self.home)
        return out

    def page_urls(self):
        return [u for u in self.by_url if '#' not in u]


_TREE = None


def tree(reload=False):
    global _TREE
    if _TREE is None or reload:
        _TREE = Tree()
    return _TREE


def url_of(rel):
    rel = rel.replace('\\', '/')
    if rel == 'index.html':
        return '/'
    if rel.endswith('/index.html'):
        return '/' + rel[:-len('index.html')]
    return '/' + rel


# ---------- the blocks ----------
BAR_JS = ('<script>(function(){var q=function(){return document.querySelectorAll(".mb-bar details[open]")};'
          'document.addEventListener("click",function(e){q().forEach(function(d){if(!d.contains(e.target))d.removeAttribute("open")})});'
          'document.addEventListener("keydown",function(e){if(e.key==="Escape")q().forEach(function(d){d.removeAttribute("open");'
          'var s=d.querySelector("summary");if(s)s.focus()})})})();</script>')


def bar(t, node, layout):
    """The top bar: brand, sections (groups as one menu), search and the action button; below 900 px the sections move into
    one Menu panel. The menus are <details> elements, so they open without JavaScript; a few lines close them on a click
    outside or on Escape."""
    sec = node.section if node else None
    cfg = t.bar
    grouped = {k: g for g in cfg.get('groups', []) for k in (list(g.get('sections', [])) + ([g['overview']] if g.get('overview') else []))}
    action = cfg.get('action')

    def cur(s):
        if node is s:
            return ' aria-current="page"'
        return ' aria-current="true"' if sec == s.section else ''

    inline, menu, seen = [], [], set()
    for s in t.sections:
        if s.section in ('home', action) or s.section in seen:
            continue
        g = grouped.get(s.section)
        if g:
            ov = t.section(g['overview']) if g.get('overview') else None
            rest = [t.section(k) for k in g.get('sections', []) if t.section(k)]
            members = ([ov] if ov else []) + rest
            seen.update(g.get('sections', []))
            if g.get('overview'):
                seen.add(g['overview'])
            here = any(m.section == sec for m in members)
            parts = []
            if ov:
                # the hub page leads the panel, labelled so a reader sees it is the section's own front page, not a repeat of the group name
                parts.append(f'<li><a href="{ov.url}"{cur(ov)}>{esc(ov.title)} overview</a></li>')
            parts += [f'<li><a href="{m.url}"{cur(m)}>{esc(m.title)}</a></li>' for m in rest]
            links = ''.join(parts)
            mark = ' class="is-current"' if here else ''
            sr = '<span class="mb-sr"> (current section)</span>' if here else ''
            inline.append(f'<li class="mb-nav-group"><details class="mb-drop"><summary{mark}>{esc(g["title"])}{sr}</summary>'
                          f'<ul class="mb-drop-panel">{links}</ul></details></li>')
            menu.append(f'<li class="mb-menu-group"><span class="mb-menu-label">{esc(g["title"])}</span><ul>{links}</ul></li>')
            continue
        inline.append(f'<li><a href="{s.url}"{cur(s)}>{esc(s.title)}</a></li>')
        menu.append(f'<li><a href="{s.url}"{cur(s)}>{esc(s.title)}</a></li>')
    act = ''
    if action and t.section(action):
        a = t.section(action)
        act = f'<a class="mb-cta" href="{a.url}"{cur(a)}>{esc(a.title)}</a>'
        menu.append(f'<li><a href="{a.url}"{cur(a)}>{esc(a.title)}</a></li>')
    home_cur = ' aria-current="page"' if node is t.home else ''
    out = ('<a class="mb-skip" href="#main">Skip to content</a>'
           '<header class="mb-bar">'
           f'<a class="mb-brand" href="/"{home_cur}><span class="mb-mark" aria-hidden="true">🛋️</span><span class="mb-name">{esc(t.site["name"])}</span></a>'
           '<nav class="mb-nav" aria-label="Sections"><ul class="mb-nav-list">' + ''.join(inline) + '</ul></nav>'
           f'<form class="mb-search" role="search" action="{t.site["search"]}" method="get">'
           '<label class="mb-sr" for="ib-q">Search the site</label>'
           '<input type="search" id="ib-q" name="q" placeholder="Search pages, docs, services" autocomplete="off" '
           'aria-controls="ib-hits" aria-describedby="ib-help">'
           '<span class="mb-sr" id="ib-help">Enter opens the results page. Arrow down moves into the suggestions.</span>'
           '<kbd class="mb-key" aria-hidden="true">/</kbd>'
           '<ul id="ib-hits" class="ib-hits" aria-label="Suggestions"></ul></form>'
           + act +
           '<details class="mb-menu"><summary><span class="mb-menu-icon" aria-hidden="true"></span>Menu</summary>'
           '<nav class="mb-menu-panel" aria-label="All sections"><ul>' + ''.join(menu) + '</ul></nav></details>'
           '</header>' + BAR_JS)
    s = t.section(sec) if sec else None
    if s is not None and s.cfg.get('banner') and layout == 'app' and node is not None and node.url != '/map/':
        out += banner()
    return out


def banner():
    """The public-demo marker on Inside and Docs app pages: open to read here; in production behind single sign-on."""
    return ('<aside class="mb-demo" aria-label="About this intranet"><span class="mb-demo-tag">Public demo</span>'
            '<span>This intranet is open to read. In production it sits behind single sign-on, with internal and restricted spaces '
            'granted per person and device.</span><a href="/inside/docs/eng/access-model/">Access model</a>'
            '<a href="/inside/tour/">Five-minute tour</a></aside>')


def page_meta(t, url, minutes=None):
    """Owner and last update of a hand-written page (the sitemap date the author set), shown beside the breadcrumbs.
    On paper pages also the reading time and a print button (ADR-0040)."""
    d = t.lastmod.get(url)
    return (f'<p class="mb-page-meta"><span>Owner {esc(t.site["owner"])}</span>'
            + (f'<span>Updated {d}</span>' if d else '')  # no <time>: the map crawler reads the first <time> as the publish date
            + (f'<span>{minutes} min read</span><button type="button" class="mb-print" onclick="window.print()">Print or save as PDF</button>'
               if minutes else '') + '</p>')


def crumbs(trail, meta=''):
    items = []
    for i, n in enumerate(trail):
        cur = ' aria-current="page"' if i == len(trail) - 1 else ''
        items.append(f'<li><a href="{n.url}"{cur}>{esc(n.title)}</a></li>')
    nav = '<nav class="mb-crumbs" aria-label="Breadcrumb"><ol>' + ''.join(items) + '</ol></nav>'
    return f'<div class="mb-crumbbar">{nav}{meta}</div>' if meta else nav


def crumbs_ld(t, trail):
    data = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', '@id': t.base + trail[-1].url + '#breadcrumb', 'itemListElement': [
        {'@type': 'ListItem', 'position': i + 1, 'name': n.title, 'item': t.base + n.url} for i, n in enumerate(trail)]}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + '</script>'


def powersuit_side(t, node):
    """The sidebar of /cto-powersuit/ and its plugin pages, in place of the section sidebar: the overview's sections,
    the plugins by area under Modules and the knowledge layer under its own section, the current page marked."""
    top, data = t.powersuit

    def mod(m):
        cur = ' aria-current="page"' if node.url == m['url'] else ''
        return f'<li><a href="{m["url"]}"{cur}><code>{esc(m["name"])}</code></a></li>'

    def group(title, mods):
        return f'<li><details open><summary><span>{esc(title)}</span></summary><ul>{"".join(mod(m) for m in mods)}</ul></details></li>'

    secs = ''
    for s in data['sections']:
        secs += f'<li><a class="mb-ps-sec" href="{top.url}#{s["id"]}">{esc(s["title"])}</a>'
        if s['id'] == 'modules':
            secs += '<ul class="mb-ps-areas">' + ''.join(group(a['title'], a['modules']) for a in data['areas']) + '</ul>'
        elif s['id'] == 'knowledge-infrastructure':
            secs += '<ul class="mb-ps-areas">' + group(data['knowledge']['title'], data['knowledge']['modules']) + '</ul>'
        secs += '</li>'
    head_cur = ' aria-current="page"' if node is top else ''
    return (f'<nav class="mb-side mb-side-ps" aria-label="{esc(top.title)}"><details class="mb-side-wrap" open>'
            f'<summary><span>{esc(top.title)}</span><span class="mb-side-n">{len(data["pages"])} plugins</span></summary>'
            f'<a class="mb-side-head" href="{top.url}"{head_cur}>{esc(top.title)}</a>'
            f'<ul class="mb-side-tree">{secs}</ul></details></nav>')


SIDEBAR_HOST = {'red-team': 'research'}  # sections whose pages show another section's sidebar, which includes them (ADR-0044)
SIDE_RECENT = 5  # pages a group lists under its index in the sidebar; the rest are on the index (ADR-0045). A page with
# `sequence: true` in site/nav.yml (chapters read in order) lists all its pages, as written
ELSEWHERE_HOMES = {'coetzeestefan.substack.com': 'Substack', 'uncovertechtalent.com': 'the Uncover Tech Talent blog'}  # hosts an `elsewhere` entry may live on, and their names (ADR-0046)


def ordered(n):
    """n's pages in the order site/nav.yml asks for: newest first by published with `order: newest` (ties keep the written
    order), else as written. The sidebar, the group index pages and the research index all list pages this way."""
    if _cfg(n).get('order') == 'newest':
        return sorted(n.kids, key=lambda k: _cfg(k)['published'], reverse=True)
    return list(n.kids)


def side(t, node):
    """The section sidebar: every page of the section, the current one marked. A group is a heading that folds out, and
    the groups of one sidebar form an accordion (<details name="mb-side">): opening one closes the others, and the group
    holding the current page is open on load. A group opens with its index page, named by `side:` (All case files), and
    lists the index's pages under it, at most SIDE_RECENT in the order of ordered(), plus the current page when it is
    older; a group with `include:` does the same with another section's overview and pages, and that section's pages
    show this sidebar (SIDEBAR_HOST). Outside groups a page with children is a disclosure, open when the current page is
    inside it (ADR-0044, ADR-0045). Open by
    default; /inside/bar.js closes it on narrow screens, where it sits above the content. /cto-powersuit/ and its plugin
    pages get the powersuit sidebar instead (powersuit_side)."""
    if node is None or node.section not in SIDEBARS:
        return ''
    if t.powersuit and (node is t.powersuit[0] or node.parent is t.powersuit[0]):
        return powersuit_side(t, node)
    sec = t.section(SIDEBAR_HOST.get(node.section, node.section))
    here = {id(n) for n in t.trail(node)}

    def link(n, label=None):
        cur = ' aria-current="page"' if n is node else ''
        return f'<a href="{n.url}"{cur}>{esc(label or _cfg(n).get("side") or n.title)}</a>'

    def holds(nodes):
        return any(id(n) in here or holds(n.kids) for n in nodes)

    ps = t.powersuit[0] if t.powersuit else None

    def recent(n):
        kids = ordered(n)
        if _cfg(n).get('sequence'):  # chapters read in order: every one, as written, no cap
            return kids
        return kids[:SIDE_RECENT] + [k for k in kids[SIDE_RECENT:] if holds([k])]

    def items(kids, inner=False):
        h = ''
        for k in kids:
            if k is ps:  # the plugin pages stay in the powersuit sidebar; elsewhere the overview is one link
                h += f'<li>{link(k)}</li>'
            elif k.group:
                inc = t.section(k.cfg_page['include']) if k.cfg_page.get('include') else None
                body = f'<li>{link(inc)}<ul class="mb-side-sub">{items(recent(inc), True)}</ul></li>' if inc else items(k.kids, True)
                op = ' open' if holds([inc] if inc else k.kids) else ''
                h += (f'<li><details class="mb-side-acc" name="mb-side"{op}><summary>{esc(k.title)}</summary>'
                      f'<ul>{body}</ul></details></li>')
            elif k.kids and inner:
                h += f'<li>{link(k)}<ul class="mb-side-sub">{items(recent(k), True)}</ul></li>'
            elif k.kids:
                op = ' open' if id(k) in here else ''
                h += f'<li><details{op}><summary>{link(k)}</summary><ul>{items(ordered(k))}</ul></details></li>'
            else:
                h += f'<li>{link(k)}</li>'
        return h

    included = [t.section(g.cfg_page['include']) for g in sec.kids if g.group and g.cfg_page.get('include')]
    count = (sum(1 for _ in _pages_under(sec)) + sum(1 + sum(1 for _ in _pages_under(i)) for i in included)
             - (sum(1 for _ in _pages_under(ps)) if ps is not None and ps.section == sec.section else 0))
    head_cur = ' aria-current="page"' if node is sec else ''
    return (f'<nav class="mb-side" aria-label="{esc(sec.title)} pages"><details class="mb-side-wrap" open>'
            f'<summary><span>{esc(sec.title)}</span><span class="mb-side-n">{count} pages</span></summary>'
            f'<a class="mb-side-head" href="{sec.url}"{head_cur}>{esc(sec.title)}</a>'
            f'<ul class="mb-side-tree">{items(ordered(sec))}</ul></details></nav>')


def _groups(n):
    """Every group node under n."""
    for k in n.kids:
        if k.group:
            yield k
        yield from _groups(k)


def home_of(url):
    """The name of the site an `elsewhere` URL lives on, or None when its host is not in ELSEWHERE_HOMES."""
    m = re.match(r'https://([^/]+)/', str(url))
    return ELSEWHERE_HOMES.get(m.group(1)) if m else None


def _elsewhere_problem(e):
    if not isinstance(e, dict) or not e.get('title') or not e.get('about'):
        return 'it needs title and about'
    for key in ('url', 'also'):
        if key in e and not home_of(e[key]):
            return f'{key} {e[key]!r} is not an https URL on a host in ELSEWHERE_HOMES'
    if 'url' not in e:
        return 'it needs url'
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(e.get('published', ''))):
        return 'it needs published as YYYY-MM-DD'
    return None


def _cfg(n):
    """The site/nav.yml entry of a page or group (cfg_page) or a section (cfg); empty for links and pages added by a build."""
    return getattr(n, 'cfg_page', None) or getattr(n, 'cfg', None) or {}


def _all_under(n):
    for k in n.kids:
        yield k
        yield from _all_under(k)


def _pages_under(n):
    for k in n.kids:
        if k.url and '#' not in k.url and not k.link:
            yield k
        yield from _pages_under(k)


def foot(t, url, src, title):
    issue = t.repo + '/issues/new?title=' + quote(f'Page {url}: ', safe='')
    legal = ''
    if t.legal:
        legal = '<nav class="mb-foot-legal" aria-label="Legal">' + ''.join(f'<a href="{esc(l["url"])}">{esc(l["title"])}</a>' for l in t.legal) + '</nav>'
    lic = t.licence  # the terms of the page's own text, for a reader and, through rel="license", for a machine (ADR-0055)
    licence = (f'<p class="mb-foot-licence">Text, images, and data: <a rel="license" href="{esc(lic["url"])}">{esc(lic["name"])}</a>, '
               f'credit "{esc(lic["attribution"])}" with a link to the page. {esc(lic["except"])} '
               f'Code: <a href="{t.repo}/blob/main/LICENSE">{esc(lic["code"])}</a>.</p>')
    return ('<footer class="mb-foot"><div class="mb-foot-in">'
            f'<p class="mb-foot-site"><a href="/"><span aria-hidden="true">🛋️</span> {esc(t.site["name"])}</a> · {esc(t.site["owner"])}</p>'
            '<p class="mb-foot-conf"><span class="conf mono" data-conformity>conformity: <a class="mono" href="/conformity/">latest run</a></span>'
            ' · self-assessment, not a certification</p>'
            f'{licence}'
            '<nav class="mb-foot-links" aria-label="This page">'
            f'<a href="{t.repo}/blob/main/{esc(src)}">Page source</a>'
            f'<a href="{t.repo}/commits/main/{esc(src)}">History</a>'
            f'<a href="{esc(issue)}">Report an issue</a></nav>'
            f'{legal}</div></footer>'
            '<script src="/conformity/footer.js" defer></script><script src="/inside/bar.js" defer></script>')


# ---------- structured data (ADR-0027) ----------
META_RE = re.compile(r'<meta (?:property|name)="([^"]+)" content="([^"]*)"')


def _metas(src):
    out = {}
    for k, v in META_RE.findall(src):
        out.setdefault(k, []).append(html.unescape(v))
    return out


def _text(fragment):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', fragment))).strip()


def defined_terms(url, src, set_id):
    """The defined terms a page already shows, as DefinedTerm nodes with the page's own wording.
    /research/terms/: each <dt> and its <dd> (the receipt line left out). /conformity/standard/: the entries of clause 3."""
    terms = []
    if url == '/research/terms/':
        for name, dd in re.findall(r'<dt>(.*?)</dt>\s*<dd>(.*?)</dd>', src, re.S):
            dd = re.sub(r'<div class="receipt">.*?</div>', '', dd, flags=re.S)
            terms.append((_text(name), _text(dd), re.sub(r'[^a-z0-9]+', '-', _text(name).lower()).strip('-')))
    elif url == '/conformity/standard/':
        m = re.search(r'<h2 id="3-terms-and-definitions">.*?(?=<h2 )', src, re.S)
        for code, name, rest in re.findall(r'<p class="thesis"><strong>(3\.\d+) ([^<]+)</strong>(.*?)</p>', m.group(0) if m else '', re.S):
            terms.append((_text(name), _text(rest), code))
    return [{'@type': 'DefinedTerm', '@id': f'{set_id}-{code}', 'name': name, 'description': desc, 'termCode': code,
             'inDefinedTermSet': {'@id': set_id}} for name, desc, code in terms if name and desc]


def page_ld(t, node, trail, url, src, layout):
    """One JSON-LD graph per page: the author (Person), the site (WebSite with its search), and the page itself
    (Article, TechArticle, CollectionPage or WebPage) with its dates, author and breadcrumb; DefinedTermSet where the
    page holds definitions. Every value comes from site/nav.yml or from the page's own metadata and text."""
    base, p = t.base, t.site['person']
    person_id, site_id = base + '/#stefan', base + '/#website'
    person = {'@type': 'Person', '@id': person_id, 'name': p['name'], 'url': base + '/', 'sameAs': p['same_as']}
    if p.get('job_title'):
        person['jobTitle'] = p['job_title']
    website = {'@type': 'WebSite', '@id': site_id, 'name': t.site['name'], 'url': base + '/', 'inLanguage': 'en',
               'author': {'@id': person_id}, 'publisher': {'@id': person_id},
               'potentialAction': {'@type': 'SearchAction', 'target': {'@type': 'EntryPoint', 'urlTemplate': base + t.site['search'] + '?q={search_term_string}'},
                                   'query-input': 'required name=search_term_string'}}
    m = _metas(src)
    cfg = getattr(node, 'cfg_page', None) or {}
    title = (m.get('og:title') or [None])[0] or (TITLE_RE.search(src).group(1) if TITLE_RE.search(src) else trail[-1].title)
    title = re.sub(r'\s*(:|·)\s*(Machine Behavior|Inside docs)$', '', html.unescape(title)).strip()
    section = node.section if node else None
    hub = url in ('/research/', '/research/red-team/', '/topics/', '/inside/docs/') or url.startswith('/topics/')
    kind = 'CollectionPage' if hub else 'TechArticle' if section == 'docs' else 'Article' if section == 'research' else 'WebPage'
    page = {'@type': kind, '@id': base + url + '#page', 'url': base + url, 'name': title, 'inLanguage': 'en',
            'isPartOf': {'@id': site_id}, 'breadcrumb': {'@id': base + url + '#breadcrumb'},
            'author': {'@id': person_id}, 'publisher': {'@id': person_id}}
    website['license'] = page['license'] = t.licence['url']  # the site's own text (ADR-0051), on the page and the site (ADR-0055)
    if kind in ('Article', 'TechArticle'):
        page['headline'] = title[:110]
        # breadcrumb belongs to WebPage: an article names the web page it is the main entity of, and that page has the trail
        page['mainEntityOfPage'] = {'@type': 'WebPage', '@id': base + url, 'breadcrumb': page.pop('breadcrumb')}
    desc = (m.get('description') or m.get('og:description') or [''])[0]
    if desc:
        page['description'] = desc
    published = str(cfg.get('published') or (m.get('article:published_time') or [''])[0])
    modified = (m.get('article:modified_time') or [''])[0] or t.lastmod.get(url, '')
    if published:
        page['datePublished'] = published
    if modified:
        page['dateModified'] = modified
    if m.get('article:tag'):
        page['keywords'] = ', '.join(m['article:tag'])
    if m.get('og:image'):
        page['image'] = m['og:image'][0]
    if cfg.get('contributor'):
        page['contributor'] = {'@type': 'SoftwareApplication', 'name': cfg['contributor']}
    graph = [person, website, page]
    set_id = base + url + '#terms'
    terms = defined_terms(url, src, set_id)
    if terms:
        graph.append({'@type': 'DefinedTermSet', '@id': set_id, 'name': title, 'url': base + url, 'hasDefinedTerm': terms})
        page['mainEntity'] = {'@id': set_id} if url == '/research/terms/' else page.get('mainEntity')
        if page['mainEntity'] is None:
            del page['mainEntity']
    sw = cfg.get('software')
    if sw:  # a page about one piece of software: SoftwareSourceCode as its main entity, from site/nav.yml (#85)
        sw_id = base + url + '#software'
        code = {'@type': 'SoftwareSourceCode', '@id': sw_id, 'name': sw['name'], 'url': base + url,
                'description': sw.get('description') or desc, 'codeRepository': sw['repository'],
                'author': {'@id': person_id}, 'mainEntityOfPage': {'@id': page['@id']}}
        for key, prop in (('alternate_name', 'alternateName'), ('license', 'license'), ('version', 'version'),
                          ('languages', 'programmingLanguage'), ('platform', 'runtimePlatform')):
            if sw.get(key):
                code[prop] = str(sw[key]) if prop == 'version' else sw[key]
        if sw.get('part_of'):
            code['isPartOf'] = {'@id': base + sw['part_of']}
        graph.append(code)
        page['mainEntity'] = {'@id': sw_id}
    data = {'@context': 'https://schema.org', '@graph': graph}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + '</script>'


def head(t, trail, has_fonts, ld=''):
    css = '' if has_fonts else '<link rel="stylesheet" href="/fonts/fonts.css">'
    css += '<link rel="stylesheet" href="/design/tokens.css"><link rel="stylesheet" href="/design/chrome.css"><link rel="stylesheet" href="/design/components.css">'
    licence = f'<link rel="license" href="{esc(t.licence["url"])}">'  # ADR-0055
    return css + licence + crumbs_ld(t, trail) + ld


# ---------- apply ----------
SOURCE_RE = re.compile(r'<meta name="mb-source" content="([^"]+)">')
TITLE_RE = re.compile(r'<title>([^<]*)</title>')


def _body_class(src, add):
    m = re.search(r'<body([^>]*)>', src)
    if not m:
        return src
    attrs = m.group(1)
    cm = re.search(r'\sclass="([^"]*)"', attrs)
    have = [c for c in (cm.group(1).split() if cm else []) if not c.startswith('mb-')]
    cls = ' '.join(have + add)
    attrs = re.sub(r'\sclass="[^"]*"', '', attrs) + f' class="{cls}"'
    return src[:m.start()] + f'<body{attrs}>' + src[m.end():]


def _insert_after(src, pattern, text):
    m = re.search(pattern, src)
    if not m:
        return None
    return src[:m.end()] + text + src[m.end():]


def _insert_before(src, pattern, text):
    m = re.search(pattern, src)
    if not m:
        return None
    return src[:m.start()] + text + src[m.start():]


READ_WPM = 230  # words per minute behind the reading time on paper pages (ADR-0040)
EXHIBIT_RE = re.compile(r'(<table\b([^>]*)>\s*<caption>)(.*?)(</caption>)', re.S)
EXHIBIT_N_RE = re.compile(r'^\s*<span class="exhibit-n">[^<]*</span>\s*')
EXHIBIT_REF_RE = re.compile(r'(<a\b(?=[^>]*\sclass="exhibit-ref")[^>]*\shref="#([\w-]+)"[^>]*>)[^<]*</a>')  # any attribute order
EXHIBIT_REF_ANY = re.compile(r'<a\b[^>]*\sclass="[^"]*\bexhibit-ref\b')  # every link that claims to be a reference


def read_minutes(src):
    """Minutes to read a page's own text at READ_WPM, rounded up, at least 1: the sheet without managed blocks, scripts or styles."""
    body = re.sub(r'\x00\w+\x00|<span class="exhibit-n">[^<]*</span>', ' ', BLOCK_RE.sub(' ', src))  # exhibit numbers: same count before and after
    body = EXHIBIT_REF_RE.sub(' ', body)  # and exhibit references, whose text the numbering pass rewrites
    m = re.search(r'<div class="sheet"[^>]*>', body)
    body = re.sub(r'<(script|style)\b.*?</\1>', ' ', body[m.end():] if m else body, flags=re.S)
    return max(1, -(-len(_text(body).split()) // READ_WPM))


def number_exhibits(src, rel=''):
    """Number every captioned table in page order: "Table N" in a span at the start of its caption (ADR-0047; the class names
    keep ADR-0040's word, exhibit). Write that number into each <a class="exhibit-ref" href="#id"> whose id is a captioned
    table's, keeping its other attributes. A reference to any other id raises, and so does a link marked exhibit-ref in any
    other form (more classes, markup in its text) (ADR-0040)."""
    ids, n, refs = {}, 0, 0

    def caption(m):
        nonlocal n
        n += 1
        tid = re.search(r'\sid="([^"]+)"', m.group(2))
        if tid:
            ids[tid.group(1)] = n
        return f'{m.group(1)}<span class="exhibit-n">Table {n}</span> {EXHIBIT_N_RE.sub("", m.group(3))}{m.group(4)}'

    def ref(m):
        nonlocal refs
        refs += 1
        if m.group(2) not in ids:
            raise ValueError(f'{rel}: exhibit reference to #{m.group(2)}, which is not a captioned table')
        return f'{m.group(1)}Table {ids[m.group(2)]}</a>'

    out = EXHIBIT_REF_RE.sub(ref, EXHIBIT_RE.sub(caption, src))
    if refs != len(EXHIBIT_REF_ANY.findall(src)):
        raise ValueError(f'{rel}: a link marked exhibit-ref is not in the form <a class="exhibit-ref" href="#id">text</a>')
    return out


def theme_for(url):
    """The data-mb-theme value for a page URL: its THEMED_PAGES entry, else the theme of the first THEMED prefix it starts with,
    else None."""
    return THEMED_PAGES.get(url) or next((theme for prefix, theme in THEMED if url.startswith(prefix)), None)


def _html_theme(src, theme):
    """Set data-mb-theme on the <html> element to theme, or remove it when theme is None."""
    m = re.search(r'<html([^>]*)>', src)
    if not m:
        return src
    attrs = re.sub(r'\sdata-mb-theme="[^"]*"', '', m.group(1)) + (f' data-mb-theme="{theme}"' if theme else '')
    return src[:m.start()] + f'<html{attrs}>' + src[m.end():]


def apply(src, rel):
    """Return the page with its managed blocks written from site/nav.yml. rel is the path from the repo root."""
    t = tree()
    url = url_of(rel)
    node = t.by_url.get(url)
    if rel == NOT_FOUND:
        trail = [t.home, Node('Page not found', '/404.html')]
    elif node is None:
        title = TITLE_RE.search(src)
        trail = [t.home, Node(html.unescape(title.group(1)).split(':')[0].strip() if title else url, url)]
    else:
        trail = t.trail(node)

    # 1. lift the managed blocks out, leaving a sentinel where each one was
    src = BLOCK_RE.sub(lambda m: f'\x00{m.group(1)}\x00', src)
    # 2. remove the old chrome
    for rx in LEGACY:
        src = rx.sub('', src)
    layout = 'read' if '<link rel="stylesheet" href="/style.css">' in src else 'app'
    ms = SOURCE_RE.search(src)
    source = ms.group(1) if ms else rel
    has_fonts = '/fonts/fonts.css' in src
    has_side = bool(node is not None and node.section in SIDEBARS and side(t, node))
    # page facts beside the breadcrumbs: hand-written pages only (generated pages carry their own byline)
    hand = ms is None and node is not None and node.url not in ('/', '/map/') and rel not in DEPLOY_ONLY and 'class="byline"' not in src
    paper = theme_for(url) == 'paper'

    blocks = {
        'head': head(t, trail, has_fonts, page_ld(t, node, trail, url, src, layout)),
        'bar': bar(t, node, layout),
        'crumbs': crumbs(trail, page_meta(t, url, read_minutes(src) if paper else None) if hand else ''),
        'side': side(t, node) if has_side else '',
        'foot': foot(t, url, source, trail[-1].title),
    }
    main_open = r'<div class="sheet"[^>]*>' if layout == 'read' else r'<main\b[^>]*>'
    main_before = r'<div class="sheet"' if layout == 'read' else r'<main\b'
    anchors = {
        'head': (_insert_before, r'</head>'),
        'bar': (_insert_after, r'<body[^>]*>'),
        'crumbs': (_insert_after, main_open),
        'side': (_insert_before, main_before),
        'foot': (_insert_before, r'</body>'),
    }
    # 3. write each block where its sentinel is, or at its anchor
    for name, body in blocks.items():
        block = f'<!-- mb:{name} -->{body}<!-- /mb:{name} -->'
        sentinel = f'\x00{name}\x00'
        if sentinel in src:
            src = src.replace(sentinel, block, 1)
            continue
        if name == 'side' and not body:
            continue
        fn, pat = anchors[name]
        nl = '\n' if name in ('bar', 'side', 'foot') else ''
        out = fn(src, pat, (block + nl) if fn is _insert_after else (block + nl))
        if out is None and name == 'crumbs':
            out = src.replace('<!-- /mb:bar -->', '<!-- /mb:bar -->' + block, 1)
        if out is None:
            raise ValueError(f'{rel}: no anchor for the {name} block ({pat})')
        src = out
    src = re.sub(r'\x00\w+\x00', '', src)  # a block this page no longer carries

    # 4. body classes and the skip-link target
    sec = node.section if node else 'none'
    src = _body_class(src, [f'mb-{layout}', f'mb-s-{sec}'] + (['mb-has-side'] if has_side else []))
    src = _html_theme(src, theme_for(url))
    if paper:
        src = number_exhibits(src, rel)
    if 'id="main"' not in src:
        if layout == 'read':
            src = re.sub(r'<div class="sheet"', '<div class="sheet" id="main" role="main"', src, count=1)
        else:
            src = re.sub(r'<main\b', '<main id="main"', src, count=1)
    src = re.sub(r'\n{3,}', '\n\n', src)
    return src


# ---------- the whole site ----------
def _redirect_from_paths():
    """The `from` URLs in site/redirects.yml (ADR-0038), read with mini_yaml, the one parser build_redirects uses,
    so the chrome pass and the builder agree on which paths are redirects. No file: an empty set. An unparseable
    file raises, so the chrome pass fails loudly rather than skip the wrong set of pages."""
    f = ROOT / 'site' / 'redirects.yml'
    if not f.exists():
        return set()
    doc = mini_yaml.load_file(str(f))
    return {r['from'] for r in (doc or {}).get('redirects') or [] if isinstance(r, dict) and 'from' in r}


def _is_redirect_stub(rel, p, from_paths):
    """A redirect stub (scripts/build_redirects.py, ADR-0038) is skipped here, so the chrome pass writes no top bar
    into it and report() does not read it as an orphan, only when its path is a `from` in site/redirects.yml AND the
    file carries the stub shape (sentinel, noindex, canonical). A sentinel at an unlisted path is a real page masking
    itself, so it is not skipped."""
    if url_of(rel) not in from_paths:
        return False
    try:
        head = p.read_text(encoding='utf-8', errors='replace')[:2000]
    except OSError:
        return False
    return '<!-- mb:redirect -->' in head and 'noindex' in head and 'canonical' in head


def page_files():
    out = []
    from_paths = _redirect_from_paths()
    for p in sorted(ROOT.rglob('*.html')):
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(SKIP_DIRS) or '/.' in rel or '/node_modules/' in rel:
            continue
        if _is_redirect_stub(rel, p, from_paths):
            continue
        if rel.endswith('/index.html') or rel in ('index.html', NOT_FOUND):
            out.append((rel, p))
    return out


def report(t, files):
    """Orphans (pages outside the tree), tree pages missing from sitemap.xml or llms.txt, sitemap URLs outside the tree."""
    sitemap = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
    llms = (ROOT / 'llms.txt').read_text(encoding='utf-8')
    in_sitemap = {u[len(t.base):] for u in re.findall(r'<loc>([^<]+)</loc>', sitemap)}
    on_disk = {url_of(rel) for rel, _ in files if rel != NOT_FOUND}
    tree_pages = set(t.page_urls())
    errors, warnings = [], []
    for rel, p in files:  # every JSON-LD block on every page must parse (ADR-0027)
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', p.read_text(encoding='utf-8'), re.S):
            try:
                json.loads(block)
            except ValueError as e:
                errors.append(f'json-ld: {rel}: invalid JSON ({e})')
    for u in sorted(on_disk - tree_pages):
        errors.append(f'orphan: {u} is a page outside site/nav.yml')
    for u in sorted(tree_pages - on_disk):
        errors.append(f'missing page: {u} is in site/nav.yml but has no index.html')
    for u in sorted(tree_pages & on_disk):
        if u not in in_sitemap:
            errors.append(f'sitemap: {u} is missing from sitemap.xml')
        if u != '/' and (t.base + u) not in llms:
            warnings.append(f'llms.txt: {u} is not listed')
    for u in sorted(in_sitemap - tree_pages):
        errors.append(f'sitemap: {u} is in sitemap.xml but outside site/nav.yml')
    return errors, warnings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    check = '--check' in argv
    deploy = '--deploy' in argv  # the deploy job: also write the pages in DEPLOY_ONLY
    t = tree()
    files = page_files()
    stale = []
    for rel, p in files:
        src = p.read_text(encoding='utf-8')
        new = apply(src, rel)
        if new != src:
            if rel in DEPLOY_ONLY and not deploy:
                continue
            stale.append(rel)
            if not check:
                p.write_text(new, encoding='utf-8')
    errors, warnings = report(t, files)
    for w in warnings:
        print('warning', w)
    for e in errors:
        print('error', e)
    if check:
        for s in stale:
            print('chrome differs from site/nav.yml:', s)
        print(f'{len(files)} pages checked: {len(stale)} differ, {len(errors)} errors, {len(warnings)} warnings')
        return 1 if stale or errors else 0
    print(f'{len(files)} pages: chrome written to {len(stale)}; {len(errors)} errors, {len(warnings)} warnings')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
