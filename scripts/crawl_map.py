#!/usr/bin/env python3
"""Crawl Stefan Coetzee's public sites and write the graph for https://machinebehavior.io/map/.
Usage: python3 scripts/crawl_map.py map/graph.json
Body links and navigation links are kept apart (kind 'body' vs 'nav'); a docs or service page's parent link is kind 'tree'.
Service pages (/inside/services/<id>/) are kind 'service'; public Grafana dashboards they link become 'dashboard' nodes.
Topic hubs (/topics/ and /topics/<key>/, scripts/build_hubs.py) are kind 'topic'; their listings are body links.
The site's own frame (top bar, demo strip, page note, footer) is navigation, never content. On the three sites only
addresses ending in '/' or '.html' are pages, and old machinebehavior.io addresses map to their new ones (site/redirects.yml).
A GitHub repository of an account that is not the owner's is marked 'cited'. A copy of a piece on another host (the same
title on a page, doc or Substack post) names the canonical copy in 'same_as': the copy that another copy's
<link rel="canonical"> points to, else the copy on the host ranked first in COPY_RANK."""
import json, os, re, sys, urllib.request, urllib.error, html, datetime
from urllib.parse import urljoin, urlparse

sys.dont_write_bytecode = True  # no __pycache__ in the repository
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mini_yaml  # noqa: E402

SITES = {'machinebehavior.io': 'mb', 'tychat.io': 'tychat', 'uncovertechtalent.com': 'utt'}
SUBSTACK = 'coetzeestefan.substack.com'
# the owner's GitHub accounts; a repository of any other account is cited work, not published work ('cited' on its node)
OWN_GITHUB = {'uncovertechtalent', 'uncovertechtalent-git'}
# copies of one piece: the canonical copy is the one another copy's <link rel="canonical"> names (ADR-0046: the blog posts of the
# series name their Substack copy). Only when no copy names another does this rank pick it: the site the piece is written for first.
COPY_RANK = {'mb': 0, 'utt': 1, 'tychat': 2, 'substack': 3}
GRAFANA = 'grafana.scoetzee.de'  # public dashboards only: /public-dashboards/<token>
UA = {'User-Agent': 'Mozilla/5.0 (site-map crawler; uncovertechtalent)'}
# old machinebehavior.io address -> new one, from the file that feeds the redirect stubs and the edge 301s (ADR-0038)
REDIRECTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'site', 'redirects.yml')
REDIRECTS = {r['from']: r['to'] for r in (mini_yaml.load_file(REDIRECTS_FILE) or {}).get('redirects') or []}

FAILED = set()
GONE = set()   # pages that answered 404 or 410: removed, not failed (map_guard.py accepts their loss)
CTYPE = {}     # url -> media type of the response
NONHTML = set()  # site pages that answer with something other than HTML (Hugo tag pages without a template serve RSS)
BLOCK = set(filter(None, os.environ.get('CRAWL_BLOCK_HOSTS', '').split(',')))  # test hook: simulate blocked hosts

def get(u):
    if urlparse(u).netloc in BLOCK:
        FAILED.add(u); print('  blocked (test)', u, file=sys.stderr); return ''
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=25)
        CTYPE[u] = r.headers.get_content_type()
        return r.read().decode('utf-8', 'ignore')
    except urllib.error.HTTPError as e:
        (GONE if e.code in (404, 410) else FAILED).add(u); print('  fetch failed', u, e, file=sys.stderr); return ''
    except Exception as e:
        FAILED.add(u); print('  fetch failed', u, e, file=sys.stderr); return ''

def norm(u):
    if '\\' in u or '%5C' in u: return None
    p = urlparse(u)
    if not p.scheme.startswith('http'): return None
    if p.netloc.endswith('substack.com') and re.search(r'/(comments|subscribe|share|about|archive)/?$', p.path): return None
    host = p.netloc.lower().removeprefix('www.').removeprefix('old.')
    parts = [x for x in p.path.split('/') if x]
    if host == 'github.com' and len(parts) >= 2:
        return f'https://github.com/{parts[0]}/{parts[1]}/'
    if host == GRAFANA and len(parts) >= 2 and parts[0] == 'public-dashboards':
        return f'https://{GRAFANA}/public-dashboards/{parts[1]}'
    if host == 'reddit.com' and len(parts) >= 4 and parts[2] == 'comments':
        return f'https://reddit.com/r/{parts[1]}/comments/{parts[3]}/' + (parts[4] + '/' if len(parts) > 4 else '')
    path = re.sub(r'/index\.html$', '/', p.path or '/')
    if not path.endswith('/') and '.' not in path.rsplit('/', 1)[-1]: path += '/'
    if host == 'machinebehavior.io': path = REDIRECTS.get(path, path)  # an old address counts for the page it moved to
    return f'https://{host}{path}'

def kind_of(u):
    host = urlparse(u).netloc
    if host in SITES:
        path = urlparse(u).path
        if not path.endswith(('/', '.html')): return None  # files (.md twins, .jsonl, .yml, images, fonts) are not pages
        if re.search(r'\.(txt|xml|json|csv|css|js|png|jpg|svg|ico|pdf)/$', path): return None
        if '/tags/' in path or '/categories/' in path: return 'tag'
        if host == 'machinebehavior.io' and path.startswith('/inside/docs/'): return 'doc'
        if host == 'machinebehavior.io' and re.match(r'^/inside/services/[^/]+/$', path): return 'service'
        if host == 'machinebehavior.io' and path.startswith('/topics/'): return 'topic'
        return 'page'
    if host == SUBSTACK and '/p/' in u: return 'substack'
    if host == 'github.com' and len([x for x in urlparse(u).path.split('/') if x]) >= 2: return 'github'
    if host == GRAFANA and re.match(r'^/public-dashboards/[0-9a-f]{16,}$', urlparse(u).path): return 'dashboard'  # a shared dashboard, not the bare path
    if host in ('reddit.com', 'redd.it', 'old.reddit.com'): return 'reddit'
    return None

def title_of(doc, u):
    m = re.search(r'<meta property="og:title" content="([^"]+)"', doc) or re.search(r'<title>([^<]+)</title>', doc)
    t = html.unescape(m.group(1)).strip() if m else ''
    t = re.sub(r'\s*(\||:|·|–|—|-)\s*(Machine Behavior|machinebehavior\.io|UncoverTechTalent|Uncover Tech Talent|TYChat|Stefan Coetzee)\s*$', '', t)
    t = re.sub(r'\s+on UncoverTechTalent$', '', t).strip()
    t = re.sub(r'(\s*·\s*[^·]+)?\s*·\s*Inside docs$', '', t).strip()  # docs <title>: page · space · Inside docs
    if not t:
        slug = [x for x in urlparse(u).path.split('/') if x]
        t = slug[-1].replace('-', ' ') if slug else urlparse(u).netloc
    return t

def desc_of(doc):
    # og:description first, then meta description; attribute order varies by generator
    found = {}
    for tag in re.findall(r'<meta\b[^>]*>', doc[:60000], re.I):
        key = re.search(r'(?:property|name)\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        val = re.search(r'content\s*=\s*"([^"]*)"', tag, re.I) or re.search(r"content\s*=\s*'([^']*)'", tag, re.I)
        if key and val: found.setdefault(key.group(1).lower(), val.group(1))
    d = html.unescape(found.get('og:description') or found.get('description') or '').strip()
    d = re.sub(r'\s+', ' ', d)
    d = re.sub(r'^Originally published at \S+\s*', '', d)  # Substack cross-posts open with the canonical note
    return d if len(d) <= 300 else d[:297].rsplit(' ', 1)[0] + '…'

# the site's own frame on machinebehavior.io (scripts/site_chrome.py, scripts/build_docs.py): links in it are navigation
CHROME_MARKED = re.compile(r'<!--\s*mb:(bar|foot)\s*-->.*?<!--\s*/mb:\1\s*-->', re.S | re.I)  # skip link, top bar, demo strip; footer
CHROME_NAMED = [re.compile(r'<(header|aside|p)\b[^>]*\bclass=["\'][^"\']*\b' + c + r'\b[^"\']*["\'][^>]*>.*?</\1>', re.S | re.I)
                for c in ('mb-bar', 'mb-demo', 'page-note')]  # the same blocks by name, for a page without the markers

FRAME = set()  # targets of frame links outside a <nav> or <footer>: an older graph can still hold these as body links

def strip_chrome(doc, base=None):
    def frame(m):  # remove a frame block; with a base, note its links that the crawler before the frame rule read as content
        if base: FRAME.update(links(re.sub(r'<(nav|footer)\b.*?</\1>', ' ', m.group(0), flags=re.S | re.I), base))
        return ' '
    body = CHROME_MARKED.sub(frame, doc)
    for rx in CHROME_NAMED: body = rx.sub(frame, body)
    # drop a <header> only when it is site chrome (it holds a nav, or is short); keep hero headers with content.
    # This runs before the navs are removed, or the <nav test could never match.
    def hdr(m):
        return ' ' if re.search(r'class=["\']?site-header|<nav\b', m.group(0), re.I) or len(re.sub(r'<[^>]+>', '', m.group(0)).split()) < 12 else m.group(0)
    body = re.sub(r'<header\b.*?</header>', hdr, body, flags=re.S | re.I)
    return re.sub(r'<(nav|footer)\b.*?</\1>', ' ', body, flags=re.S | re.I)

CANONICAL = {}  # url -> the address its <link rel="canonical"> names, for the pages this crawl could read (see CARRIED_TIE)
DASH_TITLES = {}  # dashboard url -> link texts seen on the crawled pages (a Grafana page needs JavaScript to show its title)
GENERIC = {'open', 'open in grafana', 'full history in grafana', 'dashboard', 'here', 'public dashboard'}

def dash_titles(doc, base):
    for href, text in re.findall(r'<a\b[^>]*href="([^"]*public-dashboards/[^"]+)"[^>]*>(.*?)</a>', doc, re.S):
        n = norm(urljoin(base, html.unescape(href)))
        t = re.sub(r'\s*\(Grafana\)$', '', html.unescape(re.sub(r'<[^>]+>', '', text)).strip())
        if n and t and t.lower() not in GENERIC: DASH_TITLES.setdefault(n, []).append(t)

def links(doc, base):
    out = []
    for a in re.findall(r'href=["\']?([^"\' >]+)', doc):
        if a.startswith(('#', 'mailto:', 'javascript:', '&')): continue  # '&quot;' starts an href written as text in a code sample
        n = norm(urljoin(base, html.unescape(a)))
        if n: out.append(n)
    return out

nodes, edges = {}, {}
def add_node(u, kind, title=None, site=None):
    if u not in nodes:
        host = urlparse(u).netloc
        nodes[u] = {'id': u, 'title': title or '', 'kind': kind, 'site': site or SITES.get(host, kind)}
    elif title and not nodes[u]['title']:
        nodes[u]['title'] = title

def add_edge(a, b, k):
    if a == b: return
    key = (a, b)
    if key not in edges or edges[key] == 'nav' and k == 'body': edges[key] = k

# 1. pages from sitemaps
pages = []
DATES = {}  # url -> YYYY-MM-DD, best known: the page's own date, else sitemap lastmod, else the Substack post date
SITEMAPS = {}  # host -> True when its sitemap was read and lists pages (the crawl report, for map_guard.py)
for host in SITES:
    sm = get(f'https://{host}/sitemap.xml')
    SITEMAPS[host] = bool(re.search(r'<url>', sm))
    for entry in re.findall(r'<url>(.*?)</url>', sm, re.S):
        loc = re.search(r'<loc>([^<]+)</loc>', entry)
        n = norm(html.unescape(loc.group(1))) if loc else None
        if n and kind_of(n):
            pages.append(n)
            lm = re.search(r'<lastmod>(\d{4}-\d{2}-\d{2})', entry)
            if lm: DATES[n] = lm.group(1)
# 2. substack posts from the archive API
ARGS = [a for a in sys.argv[1:] if not a.startswith('--report=')]
REPORT = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--report=')), None)
OUT = ARGS[0] if ARGS else 'graph.json'
SUB_SOURCE = 'archive'
ARCHIVE_LIMIT = 50  # posts asked of the Substack archive; the report names it, because a full listing proves no removal
try:
    PREV = json.load(open(OUT))
except Exception:
    PREV = {'nodes': [], 'links': []}
subs = []
try:
    arch = json.loads(get(f'https://{SUBSTACK}/api/v1/archive?sort=new&limit={ARCHIVE_LIMIT}') or '[]')
    for p in arch:
        u = norm(p.get('canonical_url', ''))
        if u:
            subs.append(u); add_node(u, 'substack', p.get('title'), 'substack')
            if (p.get('post_date') or '')[:10]: DATES[u] = p['post_date'][:10]
except Exception as e:
    print('substack archive failed', e, file=sys.stderr)
if not subs:  # RSS fallback
    SUB_SOURCE = 'feed'
    rss = get(f'https://{SUBSTACK}/feed')
    for item in re.findall(r'<item>(.*?)</item>', rss, re.S):
        lm = re.search(r'<link>([^<]+)</link>', item); tm = re.search(r'<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>', item, re.S)
        u = norm(lm.group(1).strip()) if lm else None
        if u:
            subs.append(u); add_node(u, 'substack', html.unescape(tm.group(1)).strip() if tm else None, 'substack')
            pd = re.search(r'<pubDate>([^<]+)</pubDate>', item)
            if pd:
                try: DATES[u] = datetime.datetime.strptime(pd.group(1).strip()[:16], '%a, %d %b %Y').strftime('%Y-%m-%d')
                except ValueError: pass
CARRIED = set()  # posts kept from the previous snapshot, not named by any listing
NAMED = list(subs)  # what the archive or the feed named, for the report; the carried-forward posts below are not in it
if subs and SUB_SOURCE == 'feed':  # the feed holds the newest posts only: keep the older ones of the previous snapshot (#425)
    older = [n for n in PREV['nodes'] if n.get('kind') == 'substack' and '/p/' in n['id'] and n['id'] not in subs]
    for n in older:
        subs.append(n['id']); add_node(n['id'], 'substack', n.get('title'), 'substack')
    CARRIED.update(n['id'] for n in older)
    if older:
        print(f'substack feed lists {len(NAMED)} posts, carried forward {len(older)} older ones', file=sys.stderr)
if not subs:  # last resort: posts known from the previous snapshot
    SUB_SOURCE = 'previous'
    for n in PREV['nodes']:
        if n.get('kind') == 'substack' and '/p/' in n['id']:
            subs.append(n['id']); add_node(n['id'], 'substack', n.get('title'), 'substack')
    CARRIED.update(subs)
    print(f'substack listing unreachable, carried forward {len(subs)} posts', file=sys.stderr)

for u in sorted(set(pages)) + subs:
    doc = get(u)
    if not doc: continue
    if CTYPE.get(u) not in ('text/html', 'application/xhtml+xml'):
        NONHTML.add(u); print('  not html, dropped', CTYPE.get(u), u, file=sys.stderr); continue
    k = kind_of(u) or 'substack'
    add_node(u, k, title_of(doc, u))
    if desc_of(doc): nodes[u]['desc'] = desc_of(doc)
    own = re.search(r'<meta[^>]+article:published_time[^>]+content="(\d{4}-\d{2}-\d{2})', doc) or \
        (k == 'page' and re.search(r'<time[^>]*datetime=["\']?(\d{4}-\d{2}-\d{2})', doc)) or \
        (k == 'page' and re.search(r'class="[^"]*(?:eyebrow|kicker|dateline)[^"]*"[^>]*>[^<]{0,120}?(\d{4}-\d{2}-\d{2})', doc))  # machinebehavior.io headers
    if own: DATES[u] = own.group(1)
    dash_titles(doc, u)
    for tag in re.findall(r'<link\b[^>]*>', doc[:60000], re.I):  # the copy this page declares canonical; attribute order varies
        if re.search(r'\brel\s*=\s*["\']?canonical\b', tag, re.I):
            href = re.search(r'\bhref\s*=\s*["\']?([^"\' >]+)', tag, re.I)
            c = norm(urljoin(u, html.unescape(href.group(1)))) if href else None
            if c: CANONICAL[u] = c
            break
    if k in ('doc', 'service'):  # docs and service pages: front matter arrives as metas; the parent link is a tree edge
        sp = re.search(r'<meta name="docs-space" content="([^"]+)"', doc)
        if sp: nodes[u]['space'] = sp.group(1)
        tags = re.findall(r'<meta property="article:tag" content="([^"]+)"', doc)
        if tags: nodes[u]['tags'] = [html.unescape(t) for t in tags]
        up = re.search(r'<link rel="up" href="([^"]+)">', doc)
        if up:
            pu = norm(urljoin(u, up.group(1)))
            add_node(pu, 'doc' if k == 'doc' else 'page'); add_edge(u, pu, 'tree')
        doc = re.sub(r'<link rel="up"[^>]*>', '', doc)
    body = strip_chrome(doc, u)
    if k == 'substack':  # only the post body counts on Substack
        m = re.search(r'<div class="available-content".*', doc, re.S)
        body = m.group(0) if m else ''
    body_links = set(links(body, u))
    nav_links = set(links(doc, u)) - body_links
    if k in ('doc', 'service'): nav_links = set()  # the docs sidebar lists the whole space; the structure is in the 'tree' edges
    if k == 'page' and urlparse(u).netloc == 'machinebehavior.io' and urlparse(u).path.startswith('/cto-powersuit/'):
        nav_links = set()  # the powersuit sidebar lists every plugin on every page; tiles, pager and body links carry the structure
    for tgt, lk in [(t, 'body') for t in body_links] + [(t, 'nav') for t in nav_links]:
        tk = kind_of(tgt)
        if not tk: continue
        if urlparse(tgt).path in ('/tags/', '/categories/'): lk = 'nav'  # "all tags" back-links are navigation
        if k == 'tag' and urlparse(tgt).path == '/blog/': lk = 'nav'      # so is "all posts" on a tag page
        if tk in ('github', 'reddit', 'dashboard'):
            add_node(tgt, tk, None, tk)
        elif tk in ('page', 'tag', 'doc', 'service', 'topic') and tgt not in nodes:
            add_node(tgt, tk)
        elif tk == 'substack':
            add_node(tgt, 'substack', None, 'substack')
        add_edge(u, tgt, lk)

# a carried-forward post that now answers 404 or 410 was deleted: it leaves the map, unless a page still links to it
for u in sorted(CARRIED & GONE):
    if not any(b == u and a != u for a, b in edges):
        nodes.pop(u, None)
        for key in [k for k in edges if u in k]:
            del edges[key]
        print('  dropped deleted post', u, file=sys.stderr)

# carry forward: for any page we could not fetch, keep its outgoing links from the previous snapshot
prev_nodes = {n['id']: n for n in PREV['nodes']}
carried = 0
for l in PREV['links']:
    if l['source'] in FAILED and l['source'] in nodes:
        tgt = norm(l['target']) or l['target']  # an older graph can hold an old address or a file as a target
        if urlparse(tgt).netloc in SITES and not kind_of(tgt): continue
        if tgt not in nodes and tgt in prev_nodes:
            pn = prev_nodes[tgt]; add_node(pn['id'], pn['kind'], pn.get('title'), pn.get('site'))
        if (l['source'], tgt) not in edges:  # a body link to a frame target came from the frame: carry it as navigation
            edges[(l['source'], tgt)] = 'nav' if l['kind'] == 'body' and tgt in FRAME else l['kind']; carried += 1
for u in FAILED:
    if u in nodes and not nodes[u]['title'] and u in prev_nodes:
        nodes[u]['title'] = prev_nodes[u].get('title', '')

# repo descriptions for the GitHub satellites (the preview card shows them)
for n in nodes.values():
    if n['kind'] == 'github' and 'desc' not in n:
        d = desc_of(get(n['id']))
        d = re.sub(r'\s*-\s*' + re.escape('/'.join(urlparse(n['id']).path.strip('/').split('/')[:2])) + r'$', '', d)
        d = re.sub(r'^Contribute to \S+ development by creating an account on GitHub\.?$', '', d)
        if d: n['desc'] = d
# any node still without a description keeps the one from the previous snapshot
for n in nodes.values():
    old = re.sub(r'^Originally published at \S+\s*', '', prev_nodes.get(n['id'], {}).get('desc', ''))
    if 'desc' not in n and old and n['id'] in FAILED:
        n['desc'] = old
if carried:
    print(f'carried forward {carried} links from {len(FAILED)} unreachable pages', file=sys.stderr)

# a node a reader cannot open as a page does not belong on the map
for u in NONHTML:
    nodes.pop(u, None)
for key in [k for k in edges if k[0] in NONHTML or k[1] in NONHTML]:
    del edges[key]
if NONHTML:
    print(f'dropped {len(NONHTML)} non-html pages', file=sys.stderr)

# dates: what this crawl found, else the previous snapshot's
for n in nodes.values():
    d = DATES.get(n['id']) or prev_nodes.get(n['id'], {}).get('date')
    if d: n['date'] = d

# a description shared by three or more pages is the site default, not a summary of the page
from collections import Counter as _C
_shared = {d for d, c in _C(n.get('desc') for n in nodes.values() if n.get('desc')).items() if c >= 3}
for n in nodes.values():
    if n.get('desc') in _shared: del n['desc']

# dashboards: the link text used most often across the crawled pages
from collections import Counter as _DC
for n in nodes.values():
    if n['kind'] == 'dashboard' and DASH_TITLES.get(n['id']):
        n['title'] = _DC(DASH_TITLES[n['id']]).most_common(1)[0][0] + ' (Grafana)'

# titles for satellites without one
for n in nodes.values():
    if not n['title']:
        parts = [x for x in urlparse(n['id']).path.split('/') if x]
        if n['kind'] == 'github': n['title'] = '/'.join(parts[:2])
        elif n['kind'] == 'reddit':
            if len(parts) >= 5: n['title'] = 'r/' + parts[1] + ': ' + parts[4].replace('_', ' ')
            elif len(parts) >= 2 and parts[0] == 'r': n['title'] = 'r/' + parts[1]
            else: n['title'] = 'Reddit post'
        elif n['kind'] == 'tag': n['title'] = '#' + parts[-1]
        elif n['kind'] == 'dashboard': n['title'] = 'Grafana dashboard'
        else: n['title'] = (parts[-1] if parts else urlparse(n['id']).netloc).replace('-', ' ')

# drop listing pages with no content links (empty tag pages)
has_body = {a for (a, b), k in edges.items() if k == 'body'} | {b for (a, b), k in edges.items() if k == 'body'}
for u in [u for u, n in nodes.items() if n['kind'] == 'tag' and u not in has_body]:
    del nodes[u]
edges = {(a, b): k for (a, b), k in edges.items() if a in nodes and b in nodes}

# repositories of other people are cited work: the map draws them apart from the owner's own repositories
for n in nodes.values():
    if n['kind'] == 'github' and urlparse(n['id']).path.strip('/').split('/')[0].lower() not in OWN_GITHUB:
        n['cited'] = True

# copies of one piece on two or more hosts: the same title, three words or more, on pages, docs and Substack posts.
# Every copy but the canonical one names it in same_as. The canonical copy is the one that the <link rel="canonical"> of
# another copy in the group names (a page that names itself says nothing). Conservative: a group where one host holds the
# title twice is left out, and so is a group whose copies name two different canonical copies. Only when no copy names
# another does COPY_RANK pick it, and then a group whose pick carries a later date than a copy is left out too.
def copy_title(n):
    t = ' '.join((n.get('title') or '').lower().split())
    return t if len(t.split()) >= 3 else None
# A page that failed to load has no canonical link this time. Without one, COPY_RANK would decide, and the tie could flip
# between two crawls. Such a page keeps the copy the previous snapshot tied it to (#428, point 4), but only in a group where
# no copy this crawl could read names a canonical copy: a canonical link read today wins over yesterday's tie.
CARRIED_TIE = {}
for u in FAILED:
    prev_same = prev_nodes.get(u, {}).get('same_as')
    if u in nodes and u not in CANONICAL and prev_same in nodes:
        CARRIED_TIE[u] = prev_same
copy_groups = {}
for n in nodes.values():
    if n['kind'] in ('page', 'doc', 'substack') and copy_title(n):
        copy_groups.setdefault(copy_title(n), []).append(n)
for group in copy_groups.values():
    hosts = [urlparse(n['id']).netloc for n in group]
    if len(set(hosts)) < 2 or len(set(hosts)) != len(hosts): continue
    ids = {n['id'] for n in group}
    named = {CANONICAL[n['id']] for n in group if CANONICAL.get(n['id']) in ids and CANONICAL[n['id']] != n['id']}
    if not named:  # no readable copy names one: a copy that failed to load keeps its previous tie
        named = {CARRIED_TIE[n['id']] for n in group if CARRIED_TIE.get(n['id']) in ids and CARRIED_TIE[n['id']] != n['id']}
    if len(named) > 1: continue
    if named:
        first = next(n for n in group if n['id'] in named)
    else:
        first = min(group, key=lambda n: (COPY_RANK.get(n['site'], 9), n['id']))
        if any(first.get('date') and n.get('date') and n['date'] < first['date'] for n in group if n is not first): continue
    for n in group:
        if n is not first: n['same_as'] = first['id']

out = {
    'generated': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
    'nodes': list(nodes.values()),
    'links': [{'source': a, 'target': b, 'kind': k} for (a, b), k in edges.items()],
}
os.makedirs(os.path.dirname(OUT) or '.', exist_ok=True)
json.dump(out, open(OUT, 'w'), indent=1)
if REPORT:  # what this crawl could and could not read, so map_guard.py can tell a removed page from a failed one (ADR-0064)
    json.dump({'generated': out['generated'], 'sitemaps': SITEMAPS, 'listed': sorted(set(pages)),
               'substack': {'host': SUBSTACK, 'limit': ARCHIVE_LIMIT, 'source': SUB_SOURCE, 'listed': sorted(set(NAMED))},
               'gone': sorted(GONE), 'failed': sorted(FAILED - GONE)}, open(REPORT, 'w'), indent=1)
from collections import Counter
print('nodes', len(out['nodes']), Counter(n['kind'] for n in out['nodes']))
print('cited', sum(1 for n in out['nodes'] if n.get('cited')), 'same_as', sum(1 for n in out['nodes'] if n.get('same_as')))
print('links', len(out['links']), Counter(l['kind'] for l in out['links']))
