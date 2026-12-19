#!/usr/bin/env python3
"""List historical Wayback captures of Shared SSL examples. Never contact the sites."""
import argparse
import csv
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode, urlsplit, unquote_plus
from urllib.request import urlopen

ARTICLE = Path(__file__).resolve().parents[1] / 'cia-2010-covert-communication-websites.bigb'
FIELDS = ['timestamp', 'original', 'statuscode', 'mimetype']
CDX = 'https://web.archive.org/cdx/search/cdx?'

def targets():
    section = ARTICLE.read_text().split('\n= Shared SSL\n', 1)[1].split('\n\\Image[', 1)[0]
    providers = re.findall(r'^\* (?:https://web\.archive\.org/\S+?\[)?([\w.-]+\.(?:com|net))\]?:', section, re.M)
    for domain in providers:
        yield 'provider', domain + '/'
    # Include the host's own homepage as well as the page the customer linked to.
    examples = '\n'.join(line for line in section.splitlines() if line.startswith('  '))
    links = re.findall(r"[` ]https://([a-zA-Z0-9.-]+)(/[^`\s\[\]]*)", examples)
    # The 2012 change is described as a delta in the article.
    links.append(('thesportsreport-world.c9.hostexcellence.com', '/register.php'))
    seen = {domain + '/' for domain in providers}
    for host, path in links:
        host = host.lower()
        if not any(host == d or host.endswith('.' + d) for d in providers):
            continue
        for kind, target in [('server', host + '/'), ('customer', host + path)]:
            if target not in seen:
                yield kind, target
                seen.add(target)

def captures(target, start, end):
    params = {'url': target, 'matchType': 'exact', 'from': start, 'to': end,
              'output': 'json', 'fl': ','.join(FIELDS), 'limit': 1000, 'showResumeKey': 'true'}
    while True:
        time.sleep(1)
        with urlopen(CDX + urlencode(params), timeout=60) as response:
            data = json.load(response)
        if data == []:
            return
        if not isinstance(data, list) or data[0] != FIELDS:
            raise ValueError('unexpected CDX header')
        rows = data[1:]
        more = len(rows) >= 2 and rows[-2] == []
        if more:
            cursor, = rows[-1]
            params['resumeKey'] = unquote_plus(cursor)
            rows = rows[:-2]
        for stamp, original, status, mime in rows:
            if not re.fullmatch(r'\d{14}', stamp) or urlsplit(original).scheme not in ('http', 'https'):
                raise ValueError('invalid CDX row')
            yield stamp, original, status or '-', mime, f'https://web.archive.org/web/{stamp}id_/{original}'
        if not more:
            return

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', action='store_true', help='Print targets without contacting Wayback')
    parser.add_argument('--from', dest='start', default='2000')
    parser.add_argument('--to', dest='end', default='2013')
    args = parser.parse_args()
    queries = list(targets())
    if not queries:
        parser.error('No Shared SSL providers found in the article')
    out = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
    if not args.plan:
        out.writerow(['kind', 'target', 'result', *FIELDS, 'replay'])
    failed = False
    for kind, target in queries:
        if args.plan:
            out.writerow([kind, target])
            continue
        count = 0
        try:
            for row in captures(target, args.start, args.end):
                out.writerow([kind, target, 'capture', *row])
                count += 1
        except (OSError, ValueError) as exc:
            failed = True
            out.writerow([kind, target, 'error', '', '', '', '', ''])
            print(target, exc, file=sys.stderr)
        else:
            if not count:
                out.writerow([kind, target, 'empty', '', '', '', '', ''])
            print(target, count, file=sys.stderr)
        sys.stdout.flush()
    return int(failed)

if __name__ == '__main__':
    sys.exit(main())
