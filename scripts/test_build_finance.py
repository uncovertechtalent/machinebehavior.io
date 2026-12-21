#!/usr/bin/env python3
"""Tests for scripts/build_finance.py (ADR-0061): the figures contract (every key, form, and limit), the rules that keep a
real company's figures off the site (sample true, the sample company, the sample note, a sample source on every amount, no
private pattern, no stray file in the public folder), the facts of the sample company, the private page (self-contained, figures escaped, never written to
or read from this repository), and --check on the committed file. Stdlib only.

    python3 scripts/test_build_finance.py

Exits 1 when a case fails.
"""
import contextlib, copy, datetime, io, json, re, shutil, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_finance as bf  # noqa: E402

SAMPLE = json.loads(bf.DATA.read_text(encoding='utf-8'))
failures = []


def ok(name, cond, extra=''):
    print(('ok   ' if cond else 'FAIL ') + name + (f': {extra}' if extra and not cond else ''))
    if not cond:
        failures.append(name)


def errs(mut, public=False):
    d = copy.deepcopy(SAMPLE)
    mut(d)
    return (bf.check_public if public else bf.check)(d)


def put(path, value):
    def go(d):
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = value
    return go


def run(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = bf.main(list(argv))
    return rc, buf.getvalue()


def sample_facts():
    """The figures file and ADR-0061 name the same number of people, and "30 days late" fits the date the invoice was due."""
    count = re.compile(r'software company of (\d+) people')
    record = (Path(__file__).resolve().parent / 'docs/eng/adr-0061-finance-desk-sample-in-public.md').read_text(encoding='utf-8')
    said = [count.findall(SAMPLE['note']), count.findall(record)]
    ok('the file and the record name the same number of people', len(said[0]) == 1 and said[0] == said[1], said)
    late = [e for e in SAMPLE['entries'] if e['state'] == 'late']
    as_of = datetime.date.fromisoformat(SAMPLE['as_of'])
    gaps = [(e['who'], (as_of - datetime.date.fromisoformat(e['date'])).days, e['what']) for e in late]
    ok('the days late fit the due date', late and all(f'{days} days late' in what for _, days, what in gaps), gaps)


def main():
    sample_facts()
    ok('the committed sample passes', not bf.check_public(SAMPLE), bf.check_public(SAMPLE))
    ok('--check passes on the committed folder', run('--check')[0] == 0)
    audit = next(i for i, e in enumerate(SAMPLE['entries']) if e['who'] == 'Security auditor')  # a bill, not money owed to us
    ok('an overdue payment is allowed', SAMPLE['entries'][audit]['eur'] < 0 and not errs(put(['entries', audit, 'date'], '2026-11-01')))
    ok('a file without the cash part is allowed', not errs(put(['cash'], None)) and not errs(put(['cash'], None), public=True))
    deal = {'price': 1000, 'rate': 100, 'days': 5, 'max': 12, 'source': 'Price list'}
    ok('an engagement is allowed', not errs(put(['engagement'], deal)))
    ok('refuses more partner days than the slider has', any('engagement.days' in e for e in errs(put(['engagement'], {**deal, 'days': 13}))))
    ok('refuses an engagement without a source', any('engagement: source' in e for e in errs(put(['engagement'], {k: v for k, v in deal.items() if k != 'source'}))))
    ok('the public file needs a sample source on an engagement', any('engagement.source' in e for e in errs(put(['engagement'], deal), public=True)))
    ok('exchange rates are one line of text', not errs(put(['rates'], 'ECB, 15 December 2026')) and any('rates' in e for e in errs(put(['rates'], 1.07))))
    ok('no balance is allowed', not errs(put(['cash', 'balance'], None)))
    for name, path, value, says in (
            ('a schema it does not know', ['schema'], 2, 'schema'),
            ('a wrong date', ['entries', 0, 'date'], '2027-02-30', 'entries[0].date'),
            ('an amount as text', ['entries', 0, 'eur'], '9000', 'entries[0].eur'),
            ('an amount that is true', ['monthly', 0, 'eur'], True, 'monthly[0].eur'),
            ('an amount that is not a number', ['monthly', 0, 'eur'], float('nan'), 'monthly[0].eur'),
            ('an unknown state', ['entries', 0, 'state'], 'paid', 'entries[0].state'),
            ('an unknown key', ['entries', 0, 'iban'], 'x', 'iban is not part'),
            ('a two-line text', ['entries', 0, 'what'], 'a\nb', 'entries[0].what'),
            ('an estimate that is false', ['entries', 0, 'estimate'], False, 'entries[0].estimate'),
            ('a lost month that is no month', ['whatif', 1, 'lost'], '2027-13', 'whatif[1].lost'),
            ('a case key used twice', ['whatif', 1, 'key'], 'down', 'whatif[1].key'),
            ('a share of income that is no share', ['whatif', 0, 'receipts'], 80, 'whatif[0].receipts'),
            ('a case that starts in the past', ['whatif', 2, 'monthly', 'from'], '2026-12-16', 'whatif[2].monthly.from'),
            ('a day that no month has', ['monthly', 1, 'day'], 32, 'monthly[1].day'),
            ('a wrong end date', ['monthly', 1, 'until'], 'soon', 'monthly[1].until'),
            ('rows that are no list', ['entries'], {}, 'entries: not a list')):
        found = errs(put(path, value))
        ok(f'refuses {name}', any(says in e for e in found), found)
    ok('refuses a missing source', any('source is missing' in e for e in errs(lambda d: d['monthly'][0].pop('source'))))
    ok('refuses a step without its reason', any('why and next' in e for e in errs(lambda d: d['entries'][0].pop('why'))))
    ok('refuses a case that changes nothing', any('changes nothing' in e for e in errs(lambda d: d['whatif'][0].pop('receipts'))))

    for name, path, value in (('sample false', ['sample'], False), ('another company', ['company'], 'Real Ltd'), ('another note', ['note'], 'Our figures.')):
        ok(f'a private file may have {name}', not errs(put(path, value)))
        ok(f'the public file may not have {name}', any('not a sample' in e for e in errs(put(path, value), public=True)))
    ok('the public file names a sample source on every amount', any('monthly[1].source' in e for e in errs(put(['monthly', 1, 'source'], 'Payroll'), public=True)))
    ok('the public file holds no private pattern', any('e-mail' in e for e in errs(put(['gaps', 0, 'who'], 'someone@example.org'), public=True)))

    tmp = Path(tempfile.mkdtemp())
    try:
        for f in bf.ALLOWED:
            shutil.copy(bf.DIR / f, tmp / f)
        (tmp / 'figures.json').write_text('{}', encoding='utf-8')
        try:
            bf.load(tmp / 'sample.json')
            stray = ''
        except bf.ContractError as e:
            stray = str(e)
        ok('a stray file in the public folder is refused by name', 'figures.json' in stray, stray)

        mine = copy.deepcopy(SAMPLE)
        mine.update(company='Real </script> Ltd', sample=False)
        (tmp / 'mine.json').write_text(json.dumps(mine), encoding='utf-8')
        out = tmp / 'mine.html'
        rc, said = run('--page', str(tmp / 'mine.json'), str(out))
        html = out.read_text(encoding='utf-8') if out.exists() else ''
        ok('--page writes a page', rc == 0 and 'data-finance-desk="#figures"' in html, said)
        ok('the page names no other file to load', ' src=' not in html and '<link' not in html and 'noindex' in html)
        ok('the page escapes the figures', html.count('</script>') == 2 and 'Real &lt;/script>' in html)
        ok('--page does not print a name or an amount', 'Real' not in said and '210000' not in said, said)
        inside = bf.ROOT / 'inside' / 'finance' / 'mine.html'
        rc, said = run('--page', str(tmp / 'mine.json'), str(inside))
        ok('--page never writes into this repository', rc == 1 and not inside.exists(), said)
        inside.unlink(missing_ok=True)  # a broken guard must not leave a file behind
        ok('--page names a folder it cannot write to', run('--page', str(tmp / 'mine.json'), str(tmp / 'none' / 'x.html'))[0] == 1)
        ok('--page never reads from this repository', run('--page', str(bf.DATA), str(out))[0] == 1)
        clone = tmp / 'clone'
        (clone / 'inside/finance').mkdir(parents=True)
        (clone / 'inside/finance/desk.js').write_text('', encoding='utf-8')
        rc, said = run('--page', str(tmp / 'mine.json'), str(clone / 'mine.html'))
        ok('--page never writes into another checkout of this repository', rc == 1 and not (clone / 'mine.html').exists(), said)
        (tmp / '.git').mkdir()
        ok('--page may write into a private repository', run('--page', str(tmp / 'mine.json'), str(out))[0] == 0)
        mine['monthly'][0]['eur'] = 'a lot'
        (tmp / 'mine.json').write_text(json.dumps(mine), encoding='utf-8')
        out.unlink(missing_ok=True)
        ok('--page writes nothing from a broken file', run('--page', str(tmp / 'mine.json'), str(out))[0] == 1 and not out.exists())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{len(failures)} failures')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
