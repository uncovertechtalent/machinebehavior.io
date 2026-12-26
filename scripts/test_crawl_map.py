#!/usr/bin/env python3
"""Tests for scripts/crawl_map.py over a small fake site and Substack archive: urlopen is replaced, nothing goes to the
network. Stdlib only.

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


def page(title, body, frame=True, date=None, canonical=None, href_first=False):
    meta = f'<meta property="article:published_time" content="{date}">' if date else ''
    if canonical:  # generators write the attributes in either order
        meta += f'<link href="{canonical}" rel="canonical">' if href_first else f'<link rel="canonical" href="{canonical}">'
    head = f'<!doctype html><html><head><title>{title}</title>{meta}</head><body>'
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
    # repositories: two of the owner's accounts (one written with capitals) and one of someone else
    '/repos/': page('Repos', '<p><a href="https://github.com/ggml-org/llama.cpp">llama.cpp</a>, '
                             '<a href="https://github.com/uncovertechtalent-git/site-infra/tree/main">site-infra</a> and '
                             '<a href="https://github.com/UncoverTechTalent/vault-kit">vault-kit</a>.</p>'),
    # copies: each title also names a Substack post in the archive below
    # the blog copy declares the Substack copy canonical (ADR-0046), as Substack writes it, without the closing slash
    '/f/': page('Write for the codec', '<p>The piece.</p>', date='2026-09-21',
                canonical='https://coetzeestefan.substack.com/p/write-for-the-codec'),
    # a page that names itself canonical says nothing: the host rank picks this site
    '/home-here/': page('A piece at home here', '<p>Home of the piece.</p>', canonical=f'{MB}/home-here/'),
    # three hosts: both site copies name the Substack copy; and a group whose copies name two different copies
    '/agree/': page('Three copies agree here', '<p>One.</p>', canonical='https://coetzeestefan.substack.com/p/three-copies-agree-here',
                    href_first=True),
    '/disagree/': page('Three copies disagree here', '<p>One.</p>',
                       canonical='https://coetzeestefan.substack.com/p/three-copies-disagree-here'),
    '/g/': page('Short title', '<p>Two words only.</p>'),
    '/h1/': page('The same title twice', '<p>One.</p>'),
    '/h2/': page('The same title twice', '<p>Two.</p>'),
    '/late/': page('A piece dated later', '<p>Dated after its Substack copy.</p>', date='2026-10-05'),
    '/linker/': page('A page that links the flipping piece', '<p><a href="/flip/">the piece</a></p>'),
}
SUBSTACK = 'https://coetzeestefan.substack.com'
ARCHIVE = [{'canonical_url': f'{SUBSTACK}/p/{slug}', 'title': title, 'post_date': f'{date}T08:00:00.000Z'}
           for slug, title, date in [('write-for-the-codec', 'Write for the codec', '2026-09-21'),
                                     ('a-piece-at-home-here', 'A piece at home here', '2026-09-24'),
                                     ('three-copies-agree-here', 'Three copies agree here', '2026-09-25'),
                                     ('three-copies-disagree-here', 'Three copies disagree here', '2026-09-26'),
                                     ('short-title', 'Short title', '2026-09-22'),
                                     ('the-same-title-twice', 'The same title twice', '2026-09-23'),
                                     ('a-piece-dated-later', 'A piece dated later', '2026-10-01'),
                                     ('a-piece-that-flips-copies', 'A piece that flips copies', '2026-09-20')]]
UTT = 'https://uncovertechtalent.com'
UTT_PAGES = {
    '/blog/agree/': page('Three copies agree here', '<p>Two.</p>', frame=False, canonical=f'{SUBSTACK}/p/three-copies-agree-here'),
    '/blog/disagree/': page('Three copies disagree here', '<p>Two.</p>', frame=False, canonical=f'{MB}/disagree/'),
}
UTT_SITEMAP = '<urlset>' + ''.join(f'<url><loc>{UTT}{p}</loc></url>' for p in UTT_PAGES) + '</urlset>'
SITEMAP = '<urlset>' + ''.join(f'<url><loc>{MB}{p}</loc></url>' for p in [*PAGES, '/e/', '/gone/', '/flip/']) + '</urlset>'
# /e/ is in the sitemap and linked from /b/ but fails to load: its links come from the previous graph, which still holds
# an old address, a file, and the frame links (brand link, CTO button) as body links, as the live graph did before this fix
PREV = {'generated': '2026-01-01T00:00Z',
        'nodes': [{'id': f'{MB}{p}', 'title': p, 'kind': 'page', 'site': 'mb'} for p in ('/e/', '/claims/', '/e/index.html.md')]
                 + [{'id': f'{MB}/flip/', 'title': 'A piece that flips copies', 'kind': 'page', 'site': 'mb',
                     'same_as': f'{SUBSTACK}/p/a-piece-that-flips-copies/'}],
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
    if url == f'{UTT}/sitemap.xml':
        return Response(UTT_SITEMAP, 'application/xml')
    if url.startswith(UTT) and url[len(UTT):] in UTT_PAGES:
        return Response(UTT_PAGES[url[len(UTT):]], 'text/html')
    if url.startswith(f'{SUBSTACK}/api/v1/archive'):
        if ARCHIVE_DOWN:  # the archive refuses the runner; the feed below still answers, with the newest post only
            raise urllib.error.HTTPError(url, 403, 'Forbidden', email.message.Message(), None)
        return Response(json.dumps(ARCHIVE), 'application/json')
    if url == f'{SUBSTACK}/feed' and ARCHIVE_DOWN:
        if FEED_DOWN:
            raise urllib.error.HTTPError(url, 403, 'Forbidden', email.message.Message(), None)
        return Response(FEED, 'application/rss+xml')
    if url == DELETED:  # an older post that was deleted on Substack
        raise urllib.error.HTTPError(url, 404, 'Not Found', email.message.Message(), None)
    if url.startswith(MB) and url[len(MB):] in PAGES:
        return Response(PAGES[url[len(MB):]], 'text/html')
    if url == f'{MB}/gone/':  # removed: in the sitemap still, but the page answers 404
        raise urllib.error.HTTPError(url, 404, 'Not Found', email.message.Message(), None)
    raise urllib.error.URLError('not on the fake site')


ARCHIVE_DOWN = FEED_DOWN = False
DELETED = f'{SUBSTACK}/p/a-deleted-post/'
FEED = (f'<rss><channel><item><title>Write for the codec</title><link>{SUBSTACK}/p/write-for-the-codec</link>'
        '<pubDate>Mon, 21 Sep 2026 08:00:00 GMT</pubDate></item></channel></rss>')


def crawl(out, report=None, prev=None):
    Path(out).write_text(json.dumps(prev or PREV))  # the deploy seeds the output file with the baseline graph
    real, argv = urllib.request.urlopen, sys.argv
    urllib.request.urlopen, sys.argv = fake_urlopen, [str(CRAWLER), str(out)] + ([f'--report={report}'] if report else [])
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
    g = crawl(Path(t) / 'graph.json', report=Path(t) / 'report.json')
    rep = json.loads((Path(t) / 'report.json').read_text())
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

# repositories of other people are cited; the owner's own are not
node = {n['id']: n for n in g['nodes']}
case('a repository of someone else is cited', node.get('https://github.com/ggml-org/llama.cpp/', {}).get('cited'), True)
case('a repository of uncovertechtalent-git is not cited', 'cited' in node.get('https://github.com/uncovertechtalent-git/site-infra/', {'cited': 1}), False)
case('a repository of UncoverTechTalent is not cited', 'cited' in node.get('https://github.com/UncoverTechTalent/vault-kit/', {'cited': 1}), False)
case('a page is never cited', sorted(i for i, n in node.items() if n.get('cited') and n['kind'] != 'github'), [])

# copies of one piece: every copy but the canonical one names it in same_as
case('a page whose canonical is the Substack copy names that copy', node.get(f'{MB}/f/', {}).get('same_as'), f'{SUBSTACK}/p/write-for-the-codec/')
case('the canonical Substack copy has no same_as', 'same_as' in node.get(f'{SUBSTACK}/p/write-for-the-codec/', {'same_as': 1}), False)
case('without a canonical to another copy, the Substack copy names the site page',
     node.get(f'{SUBSTACK}/p/a-piece-at-home-here/', {}).get('same_as'), f'{MB}/home-here/')
case('... and the site page has no same_as', 'same_as' in node.get(f'{MB}/home-here/', {'same_as': 1}), False)
case('three hosts naming one canonical copy: both other copies name it',
     [node.get(i, {}).get('same_as') for i in (f'{MB}/agree/', f'{UTT}/blog/agree/', f'{SUBSTACK}/p/three-copies-agree-here/')],
     [f'{SUBSTACK}/p/three-copies-agree-here/', f'{SUBSTACK}/p/three-copies-agree-here/', None])
case('copies naming two different canonical copies tie nothing',
     sorted(i for i in (f'{MB}/disagree/', f'{UTT}/blog/disagree/', f'{SUBSTACK}/p/three-copies-disagree-here/') if 'same_as' in node.get(i, {})), [])
case('a title of two words ties nothing', sorted(i for i in (f'{MB}/g/', f'{SUBSTACK}/p/short-title/') if 'same_as' in node.get(i, {})), [])
case('a title twice on one host ties nothing',
     sorted(i for i in (f'{MB}/h1/', f'{MB}/h2/', f'{SUBSTACK}/p/the-same-title-twice/') if 'same_as' in node.get(i, {})), [])
case('under the host rank, a pick dated after its copy ties nothing',
     sorted(i for i in (f'{MB}/late/', f'{SUBSTACK}/p/a-piece-dated-later/') if 'same_as' in node.get(i, {})), [])
# /flip/ fails to load this time, so its canonical link is unknown; it keeps the tie of the previous snapshot instead of
# letting the host rank flip it (machinebehavior.io ranks before Substack).
case('a page that failed to load keeps its previous copy tie', node.get(f'{MB}/flip/', {}).get('same_as'), f'{SUBSTACK}/p/a-piece-that-flips-copies/')
case('... and the copy it names has no same_as', 'same_as' in node.get(f'{SUBSTACK}/p/a-piece-that-flips-copies/', {'same_as': 1}), False)
case('same_as names a node of the graph', sorted(n['same_as'] for n in g['nodes'] if n.get('same_as') and n['same_as'] not in node), [])

# the crawl report that scripts/map_guard.py reads (ADR-0064)
case('report: sitemaps read and failed', rep['sitemaps'], {'machinebehavior.io': True, 'tychat.io': False, 'uncovertechtalent.com': True})
case('report: a page answering 404 is gone, not failed', (f'{MB}/gone/' in rep['gone'], f'{MB}/gone/' in rep['failed']), (True, False))
case('report: a page that failed to load is failed', f'{MB}/e/' in rep['failed'], True)
case('report: the sitemap lists its pages', {f'{MB}/e/', f'{MB}/gone/', f'{UTT}/blog/agree/'} <= set(rep['listed']), True)
case('report: the Substack posts came from the archive', rep['substack']['source'], 'archive')
case('report: the archive posts are listed', f'{SUBSTACK}/p/write-for-the-codec/' in rep['substack']['listed'], True)
case('report: same generated as the graph', rep['generated'], g['generated'])

# #425: the archive refuses the runner and the feed names only the newest post. The older posts of the previous graph
# stay on the map, and the report lists only what the feed named, so map_guard.py cannot take an older post for removed.
OLDER = f'{SUBSTACK}/p/an-older-post/'
PREV_SUB = dict(PREV, nodes=PREV['nodes'] + [{'id': OLDER, 'title': 'An older post', 'kind': 'substack', 'site': 'substack'},
                                            {'id': DELETED, 'title': 'A deleted post', 'kind': 'substack', 'site': 'substack'}])
ARCHIVE_DOWN = True
with tempfile.TemporaryDirectory() as t:
    g2 = crawl(Path(t) / 'graph.json', report=Path(t) / 'report.json', prev=PREV_SUB)
    rep2 = json.loads((Path(t) / 'report.json').read_text())
ARCHIVE_DOWN = False
node2 = {n['id']: n for n in g2['nodes']}
case('feed fallback: the report says the posts came from the feed', rep2['substack']['source'], 'feed')
case('feed fallback: the feed post is listed', rep2['substack']['listed'], [f'{SUBSTACK}/p/write-for-the-codec/'])
case('feed fallback: an older post is carried forward', node2.get(OLDER, {}).get('title'), 'An older post')
case('feed fallback: the carried post is not listed as named', OLDER in rep2['substack']['listed'], False)
case('feed fallback: a carried post that answers 404 leaves the map', DELETED in node2, False)

# Both the archive and the feed refuse: the posts of the previous graph are carried forward, and nothing counts as named.
ARCHIVE_DOWN = FEED_DOWN = True
with tempfile.TemporaryDirectory() as t:
    g3 = crawl(Path(t) / 'graph.json', report=Path(t) / 'report.json', prev=PREV_SUB)
    rep3 = json.loads((Path(t) / 'report.json').read_text())
ARCHIVE_DOWN = FEED_DOWN = False
case('last resort: the report says previous', rep3['substack']['source'], 'previous')
case('last resort: nothing is listed as named', rep3['substack']['listed'], [])
case('last resort: the older post stays on the map', OLDER in {n['id'] for n in g3['nodes']}, True)

if FAILED:
    print('\n'.join(FAILED))
    sys.exit(1)
print('crawl_map: all cases pass')
