"""gwt-fulltext: query URLs for the FamilySearch full-text search, and a check of a pasted image transcript.

  gwt-fulltext url --group DGS --text PHRASE [--text PHRASE ...] [--variants NAME]
  gwt-fulltext variants NAME
  gwt-fulltext scan FILE --name NAME [--name NAME ...] [--cutoff 0.75]

Nothing here touches the network. `url` only writes the address to open in the browser tab the user is already
signed in on. `scan` reads a text file you saved from an image's TRANSCRIPT. The transcript is a machine reading:
a name found in a different spelling is listed as "check on the image", never as a finding.
"""
import argparse
import difflib
import re
import sys
import urllib.parse

BASE = 'https://www.familysearch.org/en/search/full-text/results'
SWAPS = (('b', 'v'), ('v', 'b'), ('r', 's'), ('s', 'r'), ('z', 'c'), ('c', 'z'), ('y', 'i'), ('i', 'y'), ('ll', 'y'))
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def variants(name):
    """The name as written, then each one-letter change a hurried hand or a machine reading makes."""
    base = name.strip().lower()
    out = [base]
    for a, b in SWAPS:
        for m in re.finditer(a, base):
            out.append(base[:m.start()] + b + base[m.end():])
    return out


def query_url(group, text):
    if not re.fullmatch(r'\d{9}', group):
        raise ValueError('the DGS number is nine digits, leading zeros included: ' + group)
    return BASE + '?' + urllib.parse.urlencode({'q.groupName': group, 'q.text': text})


def scan(lines, names, cutoff):
    hits = []
    for number, line in enumerate(lines, 1):
        for word in WORD.findall(line):
            hits.extend(match_word(number, word, names, cutoff))
    return hits


def match_word(number, word, names, cutoff):
    found = []
    for name in names:
        low = word.lower()
        if low == name.lower():
            found.append((number, 'exact', word, name))
        elif difflib.SequenceMatcher(None, low, name.lower()).ratio() >= cutoff:
            found.append((number, 'check on the image', word, name))
    return found


def cmd_url(args):
    texts = list(args.text)
    if args.variants:
        texts.extend(variants(args.variants))
    for text in dict.fromkeys(texts):
        print(query_url(args.group, text))
    return 0


def cmd_variants(args):
    print('\n'.join(variants(args.name)))
    return 0


def cmd_scan(args):
    with open(args.file, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        lines = fh.read().splitlines()
    hits = scan(lines, args.name, args.cutoff)
    for number, kind, word, name in hits:
        print(f'{number}\t{kind}\t{word}\t{name}\t{lines[number - 1].strip()}')
    return 0 if hits else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-fulltext', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    u = sub.add_parser('url', help='the full-text search address for a group and a phrase')
    u.add_argument('--group', required=True, help='the DGS number of the film, nine digits')
    u.add_argument('--text', action='append', default=[], help='a phrase to search (repeatable)')
    u.add_argument('--variants', default='', help='also one address per spelling variant of this surname')
    u.set_defaults(fn=cmd_url)
    v = sub.add_parser('variants', help='spelling variants of a name')
    v.add_argument('name')
    v.set_defaults(fn=cmd_variants)
    s = sub.add_parser('scan', help='where the names appear in a saved image transcript')
    s.add_argument('file')
    s.add_argument('--name', action='append', required=True, help='a name to look for (repeatable)')
    s.add_argument('--cutoff', type=float, default=0.75, help='how close a word must be to count as a doubtful reading')
    s.set_defaults(fn=cmd_scan)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError) as exc:
        print('gwt-fulltext:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
