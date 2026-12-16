#!/usr/bin/env python3
"""The finance desk of the CFO seat on /inside/ (ADR-0061): the contract of its figures file, and a private page from one.

    python3 scripts/build_finance.py --check                  exit 1 when inside/finance/sample.json breaks the contract
                                                              or is not plainly a sample
    python3 scripts/build_finance.py --page FIGURES OUT.html  write one self-contained page from a private figures file;
                                                              refuses to write or read inside this repository

The desk is one script (inside/finance/desk.js) that reads one file. The public page reads the sample company. A real
company's figures never enter this repository: the only figures file allowed here is sample.json, it must say sample,
carry the company name below, and name a sample source on every amount. A file that breaks a rule is named and refused;
nothing is rewritten. The contract allows exactly the keys below. Stdlib only. Tests: python3 scripts/test_build_finance.py
and node --test scripts/test_finance_desk.mjs.
"""
import base64, datetime, json, re, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import vault_export as ve  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / 'inside' / 'finance'
DATA = DIR / 'sample.json'
ALLOWED = {'sample.json', 'desk.js', 'desk.css'}  # nothing else belongs in the public folder
SCHEMA = 1
SAMPLE_COMPANY = 'Sample company'
SAMPLE_NOTE = 'Invented figures'
SAMPLE_SOURCE = 'Sample: '
STATES = ('hold', 'late', 'open', 'due')
MAX_TEXT, MAX_ROWS, MAX_EUR = 240, 200, 1e9
KEY_RX = re.compile(r'[a-z][a-z0-9-]{0,31}')
MONTH_RX = re.compile(r'\d{4}-(?:0[1-9]|1[0-2])')
# every object's keys: required, then optional
TOP = ({'schema', 'company', 'sample', 'as_of', 'currency', 'note', 'rates', 'cash', 'entries', 'monthly', 'whatif', 'engagement', 'gaps'}, set())
CASH = ({'balance', 'source'}, set())
ENTRY = ({'date', 'who', 'what', 'eur', 'state', 'source'}, {'why', 'next', 'estimate'})
MONTHLY = ({'who', 'what', 'eur', 'source'}, {'day', 'until', 'estimate'})
WHATIF = ({'key', 'label', 'note'}, {'once', 'monthly', 'receipts', 'lost'})
ENGAGEMENT = ({'price', 'rate', 'days', 'max', 'source'}, set())
GAP = ({'what', 'who'}, set())


class ContractError(ValueError):
    pass


def _keys(x, spec, where, errs):
    if not isinstance(x, dict):
        errs.append(f'{where}: not an object')
        return False
    need, may = spec
    for k in sorted(need - set(x)):
        errs.append(f'{where}: {k} is missing')
    for k in sorted(set(x) - need - may):
        errs.append(f'{where}: {k} is not part of the contract')
    return not need - set(x)


def _text(v, where, errs):
    if not isinstance(v, str) or not v.strip() or v != v.strip() or len(v) > MAX_TEXT or ve.hidden(v):
        errs.append(f'{where}: not one line of text with at most {MAX_TEXT} characters')


def _num(v, where, errs, low=-MAX_EUR, zero=False, high=MAX_EUR):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high or (v == 0 and not zero):
        errs.append(f'{where}: not an amount')


def _date(v, where, errs):
    try:
        if not isinstance(v, str) or datetime.date.fromisoformat(v).isoformat() != v:
            raise ValueError
    except ValueError:
        errs.append(f'{where}: not a date like 2026-12-16')


def _later(v, as_of, where, errs):
    """A case lies ahead. A dated payment may be overdue (the desk counts it on the next day); a case may not."""
    if isinstance(v, str) and isinstance(as_of, str) and v <= as_of:
        errs.append(f'{where}: not after as_of')


def _rows(doc, key, spec, errs):
    rows = doc[key]
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        errs.append(f'{key}: not a list of at most {MAX_ROWS} rows')
        return
    for i, x in enumerate(rows):
        if _keys(x, spec, f'{key}[{i}]', errs):
            yield f'{key}[{i}]', x


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def check(doc):
    """Every way the file breaks the contract; an empty list means the desk may show it."""
    errs = []
    if not _keys(doc, TOP, 'figures', errs):
        return errs
    if doc['schema'] != SCHEMA or isinstance(doc['schema'], bool):
        errs.append(f'schema: must be {SCHEMA}')
    if not isinstance(doc['sample'], bool):
        errs.append('sample: not true or false')
    if doc['currency'] != 'EUR':
        errs.append('currency: must be EUR')
    _text(doc['company'], 'company', errs)
    _text(doc['note'], 'note', errs)
    _date(doc['as_of'], 'as_of', errs)
    if doc['rates'] is not None:
        _text(doc['rates'], 'rates', errs)
    if doc['cash'] is not None and _keys(doc['cash'], CASH, 'cash', errs):  # null: a copy for readers who do not see the cash
        if doc['cash']['balance'] is not None:
            _num(doc['cash']['balance'], 'cash.balance', errs, zero=True)
        _text(doc['cash']['source'], 'cash.source', errs)
    for w, x in _rows(doc, 'entries', ENTRY, errs):
        _date(x['date'], f'{w}.date', errs)
        _num(x['eur'], f'{w}.eur', errs)
        if x['state'] not in STATES:
            errs.append(f'{w}.state: not one of {list(STATES)}')
        for k in ('who', 'what', 'source') + tuple(k for k in ('why', 'next') if k in x):
            _text(x[k], f'{w}.{k}', errs)
        if ('why' in x) != ('next' in x):
            errs.append(f'{w}: why and next come together')
    for w, x in _rows(doc, 'monthly', MONTHLY, errs):
        _num(x['eur'], f'{w}.eur', errs)
        for k in ('who', 'what', 'source'):
            _text(x[k], f'{w}.{k}', errs)
        if 'day' in x and (isinstance(x['day'], bool) or not isinstance(x['day'], int) or not 1 <= x['day'] <= 31):
            errs.append(f'{w}.day: not a day of the month')
        if 'until' in x:
            _date(x['until'], f'{w}.until', errs)
    seen = set()
    for w, x in _rows(doc, 'whatif', WHATIF, errs):
        if not isinstance(x['key'], str) or not KEY_RX.fullmatch(x['key']) or x['key'] in seen:
            errs.append(f'{w}.key: not a short key, or used twice')
        seen.add(str(x['key']))
        _text(x['label'], f'{w}.label', errs)
        _text(x['note'], f'{w}.note', errs)
        if not set(x) & WHATIF[1]:
            errs.append(f'{w}: changes nothing')
        for j, o in enumerate(x['once'] if isinstance(x.get('once', []), list) else [None]) if 'once' in x else ():
            if _keys(o, ({'date', 'eur'}, set()), f'{w}.once[{j}]', errs):
                _date(o['date'], f'{w}.once[{j}].date', errs)
                _num(o['eur'], f'{w}.once[{j}].eur', errs)
                _later(o['date'], doc['as_of'], f'{w}.once[{j}].date', errs)
        if 'monthly' in x and _keys(x['monthly'], ({'from', 'eur'}, {'until'}), f'{w}.monthly', errs):
            _num(x['monthly']['eur'], f'{w}.monthly.eur', errs)
            for k in ('from', 'until'):
                if k in x['monthly']:
                    _date(x['monthly'][k], f'{w}.monthly.{k}', errs)
                    _later(x['monthly'][k], doc['as_of'], f'{w}.monthly.{k}', errs)
        if 'receipts' in x:
            _num(x['receipts'], f'{w}.receipts', errs, low=0, zero=True, high=2)  # a share: 0.8 is 20% less
        if 'lost' in x and not (isinstance(x['lost'], str) and MONTH_RX.fullmatch(x['lost'])):
            errs.append(f'{w}.lost: not a month like 2027-02')
    g = doc['engagement']
    if g is not None and _keys(g, ENGAGEMENT, 'engagement', errs):
        for k in ('price', 'rate', 'max'):
            _num(g[k], f'engagement.{k}', errs, low=0)
        _num(g['days'], 'engagement.days', errs, low=0, zero=True)
        _text(g['source'], 'engagement.source', errs)
        if not errs and g['days'] > g['max']:
            errs.append('engagement.days: more than max')
    for w, x in _rows(doc, 'gaps', GAP, errs):
        _text(x['what'], f'{w}.what', errs)
        _text(x['who'], f'{w}.who', errs)
    for where, x in [(f'{k}[{i}]', r) for k in ('entries', 'monthly') for i, r in enumerate(doc[k] if isinstance(doc[k], list) else [])]:
        if isinstance(x, dict) and 'estimate' in x and x['estimate'] is not True:
            errs.append(f'{where}.estimate: true, or leave it out')
    return errs


def check_public(doc):
    """The contract, and what makes a file safe to publish: it says sample in four places, and holds no private pattern."""
    errs = check(doc)
    if errs:
        return errs
    if doc['sample'] is not True or doc['company'] != SAMPLE_COMPANY or not doc['note'].startswith(SAMPLE_NOTE):
        errs.append(f'not a sample: the public file needs sample true, the company {SAMPLE_COMPANY!r}, and a note that starts with {SAMPLE_NOTE!r}')
    sourced = ([('cash', doc['cash'])] if doc['cash'] else []) + [(f'{k}[{i}]', x) for k in ('entries', 'monthly') for i, x in enumerate(doc[k])]
    if doc['engagement']:
        sourced.append(('engagement', doc['engagement']))
    for where, x in sourced:
        if not x['source'].startswith(SAMPLE_SOURCE):
            errs.append(f'{where}.source: must start with {SAMPLE_SOURCE!r} in the public file')
    for t in _strings(doc):
        hits = ve.private_hits(t)
        if hits:
            errs.append(f'a text holds a private pattern ({", ".join(hits)})')
    return errs


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise ContractError(f'{Path(path).name}: not readable as JSON ({e.__class__.__name__})')


def load(path=None):
    """The public figures, or a ContractError that names every fault, a stray file in the public folder included."""
    path = Path(path or DATA)
    errs = [f'{p.name}: only {", ".join(sorted(ALLOWED))} may be in inside/finance/' for p in sorted(path.parent.iterdir()) if p.name not in ALLOWED]
    errs += check_public(read(path))
    if errs:
        raise ContractError('\n'.join(errs))
    return read(path)


def page(doc):
    """One HTML file with the figures, the script, the styles, and the fonts inside it, so it opens from a folder."""
    font = ''.join(f"@font-face{{font-family:'Space Grotesk';font-weight:{w};src:url(data:font/woff2;base64,"
                   f"{base64.b64encode((ROOT / f'fonts/space-grotesk-latin-{w}-normal.woff2').read_bytes()).decode()})}}" for w in (400, 700))
    css = ''.join((ROOT / f).read_text(encoding='utf-8') for f in ('design/tokens.css', 'design/components.css', 'inside/finance/desk.css'))
    data = json.dumps(doc, ensure_ascii=False).replace('<', '\\u003c')
    name = doc['company'].replace('&', '&amp;').replace('<', '&lt;')
    return (f'<!doctype html>\n<html lang="en" data-mb-theme="intranet"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>Finance desk: {name}</title><style>{font}{css}'
            f'*{{box-sizing:border-box}}body{{margin:0;background:var(--mb-surface);font-family:var(--mb-font-sans);color:var(--mb-text)}}'
            f'main{{max-width:1080px;margin:0 auto;padding:20px 18px 60px}}h1{{font-size:26px}}.fd{{background:var(--mb-surface-raised);border:1px solid var(--mb-line);border-radius:12px;padding:20px}}'
            f'</style></head><body><main><h1>Finance desk: {name}</h1><div class="fd" data-finance-desk="#figures"></div></main>'
            f'<script type="application/json" id="figures">{data}</script>\n<script type="module">\n{(DIR / "desk.js").read_text(encoding="utf-8")}</script></body></html>\n')


def inside_repo(p):
    """True in any checkout of this repository, a worktree or a second clone included. It looks for the desk itself and not
    for .git, because a private repository is a good home for a private file."""
    return any(d == ROOT or (d / 'inside/finance/desk.js').exists() for d in Path(p).expanduser().resolve().parents)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv == ['--check']:
            doc = load()
            print(f'build_finance: {DATA.relative_to(ROOT)} is a sample within the contract, {len(doc["entries"])} dated payments and {len(doc["monthly"])} monthly lines')
            return 0
        if len(argv) == 3 and argv[0] == '--page':
            src, out = (Path(a).expanduser() for a in argv[1:])
            if inside_repo(src) or inside_repo(out):
                raise ContractError('a private figures file and its page stay outside this public repository')
            doc = read(src)
            errs = check(doc)
            if errs:
                raise ContractError('\n'.join(errs))
            try:
                out.write_text(page(doc), encoding='utf-8')
            except OSError as e:
                raise ContractError(f'the page could not be written ({e.__class__.__name__})')
            print(f'build_finance: page written, {len(doc["entries"])} dated payments and {len(doc["monthly"])} monthly lines')
            return 0
    except ContractError as e:
        print('build_finance: refused (ADR-0061):', file=sys.stderr)
        for line in str(e).splitlines():
            print('  ' + line, file=sys.stderr)
        return 1
    print('usage: build_finance.py --check | --page FIGURES.json OUT.html', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
