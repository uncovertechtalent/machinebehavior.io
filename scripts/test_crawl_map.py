#!/usr/bin/env python3
"""Tests for scripts/crawl_map.py over a small fake site: urlopen is replaced, nothing goes to the network. Stdlib only.

    python3 scripts/test_crawl_map.py

Exits 1 when a case fails.
"""
import contextlib, email.message, io, json, runpy, sys, tempfile, urllib.error, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the repository
CRAWLER = Path(__file__).resolve().parent / 'crawl_map.py'
MB = 'https://machinebehavior.io'
REPO = 'https://github.com/uncovertechtalent/machinebehavior.io'

# The frame as scripts/site_chrome.py and scripts/build_docs.py write it: the top bar (brand link, CTO button) and the
# demo strip inside the mb:bar markers, the footer inside mb:foot, the page note under a docs page. The bar holds more
# than 12 words, as the real one does, so the crawler's short-header rule alone does not remove it.
BAR = ('<!-- mb:bar --><a class="mb-skip" href="#main">Skip to content</a><header class="mb-bar">'
       '<a class="mb-brand" href="/"><span class="mb-name">Machine Behavior</span></a>'
       '<nav class="mb-nav" aria-label="Sections"><ul><li><a href="/research/">Research</a></li>'
       '<li><a href="/conformity/">Conformity</a></li><li><a href="/inside/">Inside</a></li></ul></nav>'
       '<form class="mb-search" role="search" action="/inside/search/"><label for="q">Search the site</label>'
       '<span id="help">Enter opens the results page. Arrow down moves into the suggestions.</span></form>'
       '<a class="mb-cta" href="/your-next-cto/">CTO</a></header>'
       '<aside class="mb-demo" aria-label="About this intranet"><span>This intranet is open to read. In production it '
       'sits behind single sign-on, with internal and restricted spaces granted per person and device.</span>'
       '<a href="/inside/docs/eng/access-model/">Access model</a><a href="/inside/tour/">Five-minute tour</a></aside>'
       '<!-- /mb:bar -->')
FOOT = ('<!-- mb:foot --><footer class="mb-foot"><a href="' + REPO + '/blob/main/x/index.html">Page source</a>'
        '<nav class="mb-foot-legal"><a href="/impressum/">Impressum</a></nav></footer><!-- /mb:foot -->')
NOTE = ('<p class="page-note">Built from <a href="' + REPO + '/tree/main/scripts/docs">scripts/docs</a> by '
        '<a href="' + REPO + '/blob/main/scripts/build_docs.py">build_docs.py</a>.</p>')


def page(title, body, frame=True):
    head = f'<!doctype html><html><head><title>{title}</title></head><body>'
    return head + (BAR if frame else '') + f'<main id="main">{body}</main>' + (FOOT if frame else '') + '</body></html>'


PAGES = {
    '/': page('Machine Behavior', '<p>Home.</p>'),
    '/your-next-cto/': page('Your next CTO', '<p>Offer.</p>'),
    '/inside/tour/': page('Tour', '<p>Tour.</p>'),
    '/research/claims/': page('Claims', '<p>Claims.</p>'),
    '/b/': page('Page B', '<p>B, and <a href="/e/">page E</a>.</p>'),
    # a content page: one real content link, a link to an old address, links to files
    '/a/': page('Page A', '<p>Read <a href="/b/">page B</a>, the <a href="/claims/">claims</a> (old address), the '
                          '<a href="/a/index.html.md">Markdown twin</a> and the <a href="/data/runs.jsonl">raw runs</a>.</p>'),
    # a docs page: the page note is frame, the content link stays
    '/inside/docs/eng/access-model/': page('Access model', '<p>See <a href="/b/">page B</a>.</p>' + NOTE),
    # the same frame without the markers: removed by name
    '/c/': (page('Page C', '', frame=False)
            .replace('<main id="main">', BAR.replace('<!-- mb:bar -->', '').replace('<!-- /mb:bar -->', '') +
                     '<main id="main"><p>On to <a href="/b/">page B</a>.</p>' + NOTE)),
    # a long header that holds a nav (another generator's frame) is frame too, also with 12 words or more
    '/d/': page('Page D', '', frame=False).replace(
        '<main id="main">', '<header class="top"><a href="/inside/tour/">Tour</a> words in the header that make it '
                            'well over twelve words long, so the length test alone keeps it <nav><a href="/research/">'
                            'Research</a></nav></header><main id="main"><p>Content: <a href="/b/">page B</a>.</p>'),
}
SITEMAP = '<urlset>' + ''.join(f'<url><loc>{MB}{p}</loc></url>' for p in [*PAGES, '/e/']) + '</urlset>'
# /e/ is in the sitemap and linked from /b/ but fails to load: its links come from the previous graph, which still holds
# an old address, a file, and the frame links (brand link, CTO button) as body links, as the live graph did before this fix
PREV = {'generated': '2026-01-01T00:00Z',
        'nodes': [{'id': f'{MB}{p}', 'title': p, 'kind': 'page', 'site': 'mb'} for p in ('/e/', '/claims/', '/e/index.html.md')],
        'links': [{'source': f'{MB}/e/', 'target': f'{MB}{p}', 'kind': 'body'}
                  for p in ('/claims/', '/e/index.html.md', '/', '/your-next-cto/')]}


class Response:
    def __init__(self, body, ctype):
        self._body = body.encode()
        self.headers = email.message.Message()
        self.headers['Content-Type'] = ctype

    def read(self):
        return self._body


def fake_urlopen(req, timeout=None):
    url = getattr(req, 'full_url', req)
    if url == f'{MB}/sitemap.xml':
        return Response(SITEMAP, 'application/xml')
    if url.startswith(MB) and url[len(MB):] in PAGES:
        return Response(PAGES[url[len(MB):]], 'text/html')
    raise urllib.error.URLError('not on the fake site')


def crawl(out):
    Path(out).write_text(json.dumps(PREV))  # the deploy seeds the output file with the baseline graph
    real, argv = urllib.request.urlopen, sys.argv
    urllib.request.urlopen, sys.argv = fake_urlopen, [str(CRAWLER), str(out)]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            runpy.run_path(str(CRAWLER), run_name='__main__')
    finally:
        urllib.request.urlopen, sys.argv = real, argv
    return json.loads(Path(out).read_text())


FAILED = []


def case(name, got, want):
    if got != want:
        FAILED.append(f'{name}: got {got!r}, want {want!r}')


with tempfile.TemporaryDirectory() as t:
    g = crawl(Path(t) / 'graph.json')
ids = {n['id'] for n in g['nodes']}
kind = {(l['source'], l['target']): l['kind'] for l in g['links']}
body_in = {}
for (s, d), k in kind.items():
    if k == 'body':
        body_in.setdefault(d, set()).add(s)

# template links: no body link into a frame target from any page
case('top bar brand link is no content link', body_in.get(f'{MB}/', set()), set())
case('top bar CTO button is no content link', body_in.get(f'{MB}/your-next-cto/', set()), set())
case('demo strip "Five-minute tour" is no content link', body_in.get(f'{MB}/inside/tour/', set()), set())
case('demo strip "Access model" is no content link', body_in.get(f'{MB}/inside/docs/eng/access-model/', set()), set())
case('page note and footer repository links are no content links', body_in.get(f'{REPO}/', set()), set())
case('the frame still counts as navigation', kind.get((f'{MB}/a/', f'{MB}/your-next-cto/')), 'nav')
case('a long header holding a nav is frame', kind.get((f'{MB}/d/', f'{MB}/inside/tour/')), 'nav')

# content links stay content
for src in ('/a/', '/c/', '/d/', '/inside/docs/eng/access-model/'):
    case(f'content link {src} -> /b/ is a body link', kind.get((f'{MB}{src}', f'{MB}/b/')), 'body')

# files are not pages
case('no .md node', sorted(i for i in ids if i.endswith('.md')), [])
case('no .jsonl node', sorted(i for i in ids if i.endswith('.jsonl')), [])
case('every own-site node is a page address',
     sorted(i for i in ids if i.startswith(MB) and not i.endswith(('/', '.html'))), [])

# old addresses count for the page they moved to (site/redirects.yml)
case('old address is no node', f'{MB}/claims/' in ids, False)
case('old address link counts for the new page', kind.get((f'{MB}/a/', f'{MB}/research/claims/')), 'body')

case('carried-forward old address counts for the new page', kind.get((f'{MB}/e/', f'{MB}/research/claims/')), 'body')
case('carried-forward file link is dropped', (f'{MB}/e/', f'{MB}/e/index.html.md') in kind, False)
case('carried-forward brand link is no content link', kind.get((f'{MB}/e/', f'{MB}/')), 'nav')
case('carried-forward CTO button link is no content link', kind.get((f'{MB}/e/', f'{MB}/your-next-cto/')), 'nav')

if FAILED:
    print('\n'.join(FAILED))
    sys.exit(1)
print('crawl_map: all cases pass')
