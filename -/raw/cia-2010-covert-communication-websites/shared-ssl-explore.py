#!/usr/bin/env python3
"""Sample the Wayback CDX index for providers in the article's Shared SSL list.

One request per provider, in CDX index order. Each response is capped separately.
No replays, live site requests or automatic pagination. Output is TSV on stdout.
"""
import argparse
import csv
import json
from http.client import HTTPException
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler

ARTICLE = Path(__file__).resolve().parents[1] / 'cia-2010-covert-communication-websites.bigb'
CDX = 'https://web.archive.org/cdx/search/cdx?'
FIELDS = ['timestamp', 'original', 'statuscode', 'mimetype']
COLUMNS = ['provider', 'result', 'host', *FIELDS, 'replay']
MAX_BYTES = 8 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def providers():
    section = ARTICLE.read_text().split('\n= Shared SSL\n', 1)[1].split('\n\\Image[', 1)[0]
    names = re.findall(r'^\* (?:https://\S+?\[)?([\w.-]+\.(?:com|net))\]?:', section, re.M)
    return sorted(set(names))


def url_filter(domain, mode):
    # CDX canonicalizes wwwNNN and www together. Filter on the original URL.
    if mode == 'all':
        return None
    if mode == 'tilde':
        return r'original:(?i)https?://[^/]+/(?:~|%7e).*'
    # A negated CDX filter with a path exception missed Condor's /%7E URL.
    # Select account paths and non-www subdomains explicitly instead.
    base = re.escape(domain) + r'\.?(?::[0-9]+)?(?:/.*)?'
    return rf'original:(?i)https?://(?:[^/]+/(?:~|%7e).*|(?!www\.{base}$)[^/]+\.{base})'


def query(domain, args):
    params = dict(url=domain, matchType='domain', output='json',
                  fl=','.join(FIELDS), collapse='original', limit=args.limit,
                  showResumeKey='true', to=args.end)
    params['from'] = args.start
    pattern = url_filter(domain, args.mode)
    if pattern:
        params['filter'] = pattern
    return CDX + urlencode(params)


def parse(data, domain, args):
    if data == []:
        return [], False
    if not isinstance(data, list) or data[0] != FIELDS:
        raise ValueError('unexpected CDX header')
    rows = data[1:]
    more = len(rows) >= 2 and rows[-2] == []
    if more:
        if not isinstance(rows[-1], list) or len(rows[-1]) != 1:
            raise ValueError('invalid CDX resume key')
        rows = rows[:-2]
    limited = more or len(rows) >= args.limit
    output = []
    seen = set()
    for row in rows[:args.limit]:
        if not isinstance(row, list) or len(row) != len(FIELDS):
            raise ValueError('invalid CDX row')
        stamp, original, status, mime = row
        if not isinstance(stamp, str) or not re.fullmatch(r'\d{14}', stamp) or not isinstance(original, str):
            raise ValueError('invalid CDX timestamp or URL')
        parts = urlsplit(original)
        host = (parts.hostname or '').rstrip('.')
        if parts.scheme not in ('http', 'https') or not (host == domain or host.endswith('.' + domain)):
            continue
        account = parts.path.lower().startswith(('/~', '/%7e'))
        if not account and (args.mode == 'tilde' or
                            (args.mode == 'default' and host in (domain, 'www.' + domain))):
            continue
        if original in seen:
            continue
        seen.add(original)
        output.append([domain, 'capture', host, stamp, original, status or '-', mime,
                       f'https://web.archive.org/web/{stamp}id_/{original}'])
    if rows and not output:
        raise ValueError('no returned rows matched the requested scope')
    return output, limited


def previous_results(path):
    groups = {}
    with path.open(newline='') as stream:
        reader = csv.reader(stream, delimiter='\t')
        if next(reader, None) != COLUMNS:
            raise ValueError(f'{path}: expected a shared-ssl-explore TSV header')
        for row in reader:
            if len(row) != len(COLUMNS) or row[1] not in ('capture', 'limited', 'empty', 'error'):
                raise ValueError(f'{path}: invalid row at line {reader.line_num}')
            groups.setdefault(row[0], []).append(row)
    for domain, rows in groups.items():
        if len(rows) > 1 and any(row[1] == 'error' for row in rows):
            raise ValueError(f'{path}: mixed results for {domain}')
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('providers', nargs='*', help='Provider domains (default: all in Shared SSL)')
    parser.add_argument('--plan', action='store_true', help='Print CDX requests without fetching')
    parser.add_argument('--retry-errors', type=Path, metavar='TSV',
                        help='Retry only error rows and write the merged TSV to stdout. '
                             'Repeat the original filters and redirect to a different file.')
    parser.add_argument('--timeout', type=int, default=60, help='Socket timeout in seconds (default 60)')
    parser.add_argument('--limit', type=int, default=500, help='CDX rows per provider, default 500')
    parser.add_argument('--from', type=int, dest='start', default=2000, help='First year (2000)')
    parser.add_argument('--to', type=int, dest='end', default=2013, help='Last year (2013)')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--include-main', action='store_const', dest='mode', const='all',
                      help='Include all main site URLs (default: subdomains plus /~ accounts)')
    mode.add_argument('--tilde-only', action='store_const', dest='mode', const='tilde',
                      help='Only /~ and /%%7E customer paths on any host')
    parser.set_defaults(mode='default')
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error('--timeout must be positive')
    if not 1 <= args.limit <= 10000 or not 1996 <= args.start <= args.end <= 9999:
        parser.error('expected --limit 1-10000 and ordered four-digit years starting in 1996 or later')
    available = providers()
    if args.retry_errors and args.providers:
        parser.error('--retry-errors reads its provider list from the TSV')
    try:
        previous = previous_results(args.retry_errors) if args.retry_errors else {}
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    selected = list(previous) if args.retry_errors else list(dict.fromkeys(args.providers)) or available
    if not selected or set(selected) - set(available):
        parser.error('choose from: ' + ', '.join(available))
    out = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    out.writerow(['provider', 'query'] if args.plan else COLUMNS)
    opener = build_opener(NoRedirect)
    failed = False
    requested = False
    for domain in selected:
        if domain in previous and previous[domain][0][1] != 'error':
            if not args.plan:
                out.writerows(previous[domain])
            continue
        url = query(domain, args)
        if args.plan:
            out.writerow([domain, url])
            continue
        if requested:
            time.sleep(1)
        requested = True
        try:
            with opener.open(url, timeout=args.timeout) as response:
                payload = response.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES:
                raise ValueError('CDX response over 8 MiB, lower --limit')
            rows, limited = parse(json.loads(payload), domain, args)
        except (OSError, ValueError, HTTPException) as exc:
            failed = True
            out.writerow([domain, 'error'] + [''] * 6)
            print(domain, 'error', exc, file=sys.stderr)
        else:
            out.writerows(rows)
            if limited or not rows:
                out.writerow([domain, 'limited' if limited else 'empty'] + [''] * 6)
            print(domain, len(rows), 'URLs on', len({r[2] for r in rows}),
                  'hosts (limited)' if limited else 'hosts', file=sys.stderr)
        sys.stdout.flush()
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
