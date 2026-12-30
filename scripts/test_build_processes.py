#!/usr/bin/env python3
"""Tests for scripts/build_processes.py (ADR-0059): the contract, the cut for one seat, the wording of a KPI that is not
measured, the blocks on the committed pages, and --check on an edited page. Stdlib only.

    python3 scripts/test_build_processes.py
"""
import copy, re, shutil, sys, tempfile, unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_masthead as bm, build_processes as pr  # noqa: E402


def base():
    kpi = {'name': 'Days', 'what': 'Days from start to end.', 'measured': False, 'source': None}
    seen = {'name': 'Findings', 'what': 'Open findings.', 'measured': True,
            'source': {'label': 'Conformity record', 'url': '/conformity/'}}
    row = {'key': 'one', 'name': 'One', 'start': 'It starts.', 'end': 'It ends.', 'lead': 'ceo', 'with': ['cto'],
           'state': 'draft', 'kpis': [kpi, seen]}
    return {'schema': 1, 'updated': '2026-12-15', 'source': 'Test.', 'states': {s: 'A state.' for s in pr.STATES},
            'processes': [row]}


BAD = {
    'key outside the contract': (lambda p: p.__setitem__('gap', 'x'), 'keys outside the contract: gap'),
    'unknown lead': (lambda p: p.__setitem__('lead', 'coo'), 'lead: not a seat'),
    'lead among the helpers': (lambda p: p.__setitem__('with', ['ceo']), 'with:'),
    'helper twice': (lambda p: p.__setitem__('with', ['cto', 'cto']), 'with:'),
    'unknown state': (lambda p: p.__setitem__('state', 'done'), 'state:'),
    'markup in the start': (lambda p: p.__setitem__('start', '<b>x'), 'angle brackets'),
    'no KPI': (lambda p: p.__setitem__('kpis', []), 'kpis:'),
    'a number on a KPI': (lambda p: p['kpis'][0].__setitem__('value', 3), 'keys outside the contract: value'),
    'measured without a source': (lambda p: p['kpis'][0].__setitem__('measured', True), 'measured without a source'),
    'measured as a word': (lambda p: p['kpis'][0].__setitem__('measured', 'no'), 'not true or false'),
    'source off the site': (lambda p: p['kpis'][1]['source'].__setitem__('url', 'https://example.com/'), 'root-absolute'),
    'source page missing': (lambda p: p['kpis'][1]['source'].__setitem__('url', '/no-such-page/'), 'no such page'),
    'source anchor missing': (lambda p: p['kpis'][1]['source'].__setitem__('url', '/inside/#seat-nobody'), 'source anchor missing'),
    'source dashboard tab missing': (lambda p: p['kpis'][1]['source'].__setitem__('url', '/inside/#dashboards/nothing'), 'source anchor missing'),
}


class Contract(unittest.TestCase):
    def test_base_conforms(self):
        self.assertEqual(pr.check(base()), [])

    def test_bad_variants(self):
        for name, (change, want) in BAD.items():
            with self.subTest(name):
                d = base()
                change(d['processes'][0])
                self.assertIn(want, '\n'.join(pr.check(d)))

    def test_key_twice(self):
        d = base()
        d['processes'].append(copy.deepcopy(d['processes'][0]))
        self.assertIn('listed twice', '\n'.join(pr.check(d)))


class Render(unittest.TestCase):
    def test_lead_sees_kpis_and_where_to_look(self):
        out = pr.seat_block('ceo', base())
        self.assertIn('Look at <a href="/conformity/">Conformity record</a>', out)
        self.assertEqual(out.count('Not measured yet'), 1)
        self.assertNotIn('Works with', out)

    def test_helper_sees_the_process_without_kpis(self):
        out = pr.seat_block('cto', base())
        self.assertIn('Works with: <a href="/inside/processes/#one">One</a>.', out)
        self.assertNotIn('pr-kpis', out)

    def test_other_seat_and_empty_file_give_nothing(self):
        self.assertEqual(pr.seat_block('cfo', base()), '')
        self.assertEqual(pr.seat_block('ceo', pr.empty()), '')


class Committed(unittest.TestCase):
    def test_every_seat_runs_a_process(self):
        seats = {s['seat'] for s in bm.load(bm.DATA)['seats']}
        self.assertEqual({p['lead'] for p in pr.load()['processes']}, seats)

    def test_every_seat_block_is_on_its_pages(self):
        doc = pr.load()
        inside, mast = ((pr.ROOT / f).read_text(encoding='utf-8') for f in ('inside/index.html', 'inside/masthead/index.html'))
        for s in bm.SEATS:
            with self.subTest(s):
                self.assertIn(pr.seat_block(s, doc), inside)
                self.assertIn(pr.seat_block(s, doc, 'h4'), mast)

    def test_every_page_with_a_seat_block_loads_its_rules(self):
        pages = [p for p in pr.ROOT.rglob('*.html') if 'class="pr-seat"' in p.read_text(encoding='utf-8')]
        self.assertTrue(pages)
        for page in pages:
            rel = page.relative_to(pr.ROOT).as_posix()
            with self.subTest(rel):
                hrefs = re.findall(r'<link rel="stylesheet" href="(/[^"?#]+)', page.read_text(encoding='utf-8'))
                css = ''.join((pr.ROOT / h.lstrip('/')).read_text(encoding='utf-8') for h in hrefs)
                self.assertRegex(re.sub(r'/\*.*?\*/', '', css, flags=re.S), r'\.pr-seat\b')

    def test_check_passes_then_fails_on_an_edited_page(self):
        self.assertEqual(pr.main(['--check']), 0)
        saved, tmp = pr.ROOT, Path(tempfile.mkdtemp())
        try:
            for rel in set(pr.PAGES.values()):
                (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
                (tmp / rel).write_text((saved / rel).read_text(encoding='utf-8').replace('Not measured yet', '42').replace('not measured yet', '42'), encoding='utf-8')
            doc = pr.load()
            real, pr.load, pr.ROOT = pr.load, lambda: doc, tmp
            try:
                self.assertEqual(pr.main(['--check']), 1)
            finally:
                pr.load, pr.ROOT = real, saved
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
