#!/usr/bin/env python3
"""gwt-cite: from a Gramps citation to a FamilySearch reference ready to cite and to open.

  gwt-cite fs --citation cite.json [--map arkmap.tsv] [--open]
  gwt-cite fs --page "ark:/61903/3:1:XXXX-XXXX, imagen 12, xywh=10,20,300,200, zoom 2"

The citation is a Gramps Web citation object (its page and attributes are read) or plain page text holding the
ark, the image number, and optionally the region (xywh=x,y,w,h) and the zoom. With --map (an arkmap) the image
is checked to be that ark: that is what "resolves" means here, since nothing is fetched. Exit 0 when it
resolves, 1 when it does not or cannot be checked, 2 on bad input. Standard library only.
"""
import argparse, json, re, sys, webbrowser

import gwt_film

IMAGE = re.compile(r'\b(?:imagen|image|img|vista|vue)\.?\s*:?\s*(\d+)', re.I)
REGION = re.compile(r'\bxywh=(\d+,\d+,\d+,\d+)')
ZOOM = re.compile(r'\b(?:zoom|aumento)\s*[:=]?\s*(\d+(?:\.\d+)?)', re.I)


def citation_text(raw):
    """The page and the attribute values of a Gramps citation object."""
    if not isinstance(raw, dict):
        raise ValueError('a citation is a JSON object')
    parts = [raw.get('page') or '']
    for a in raw.get('attribute_list') or []:
        parts.append(f'{a.get("type", "")} {a.get("value", "")}')
    return '\n'.join(parts)


def reference(text, image=None):
    """{ark, image, region, zoom} of the text; image and ark must each be one."""
    arks = set(gwt_film.ARK.findall(text))
    images = {image} if image else {int(n) for n in IMAGE.findall(text)}
    if len(arks) != 1 or len(images) != 1 or not min(images, default=0):
        raise ValueError(f'want one ark and one image number, found {len(arks)} and {len(images)}')
    region, zoom = REGION.search(text), ZOOM.search(text)
    return {'ark': arks.pop(), 'image': images.pop(), 'region': region and region.group(1),
            'zoom': zoom and zoom.group(1)}


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-cite', description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    fs = sub.add_parser('fs', help='a FamilySearch reference from a Gramps citation')
    src = fs.add_mutually_exclusive_group(required=True)
    src.add_argument('--citation', help='a citation object saved as JSON')
    src.add_argument('--page', help='the page text of the citation')
    fs.add_argument('--image', type=int, help='the image number, when the citation lacks it')
    fs.add_argument('--map', help='arkmap that proves the image is that ark')
    fs.add_argument('--open', action='store_true', help='open the address in the browser')
    a = p.parse_args(argv)
    try:
        if a.citation:
            with open(a.citation, encoding='utf-8') as fh:
                text = citation_text(json.load(fh))
        else:
            text = a.page
        ref = reference(text, a.image)
        mapped = gwt_film.read_map(a.map).get(ref['image'], '') if a.map else None
    except (OSError, ValueError) as exc:
        print(f'gwt-cite: {exc}', file=sys.stderr)
        return 2
    url = gwt_film.viewer_url(ref['ark'], ref['image'])
    extra = ''.join(f', {k} {ref[k]}' for k in ('region', 'zoom') if ref[k])
    print(f'FamilySearch, ark:/61903/{ref["ark"]}, imagen {ref["image"]}{extra}. {url}')
    found = mapped is not None and ref['ark'] in gwt_film.ARK.findall(mapped)
    print('gwt-cite: resuelve (arkmap)' if found else 'gwt-cite: ' + (
        'NO resuelve: el arkmap no da ese ark para esa imagen' if a.map else 'sin comprobar: pasa --map'),
        file=sys.stderr)
    if a.open:
        webbrowser.open(url)
    return 0 if found else 1


if __name__ == '__main__':
    sys.exit(main())
