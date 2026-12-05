"""gwt-ad37: addresses and crop boxes for the public viewer of the Indre-et-Loire departmental archives.

  gwt-ad37 register --ark ARK
  gwt-ad37 list --ark ARK [--count 400]
  gwt-ad37 image --uuid UUID
  gwt-ad37 halves --width W --height H [--target 1500]
  gwt-ad37 scan --count N --every N --width W --height H [--strip 12]

Nothing here touches the network. The addresses are for one request at a time, with a pause, in a browser or by
hand. The viewer serves whole images only: `halves` gives the boxes to cut a double page locally.
"""
import argparse
import re
import sys

HOST = 'https://archives.touraine.fr'
ARK = re.compile(r'[A-Za-z0-9]{12}')
UUID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')


def check_ark(ark):
    if not ARK.fullmatch(ark):
        raise ValueError('an ark is 12 letters and digits: ' + ark)
    return ark


def register_url(ark):
    return f'{HOST}/ark:/37621/{check_ark(ark)}'


def list_url(ark, count):
    if count < 1:
        raise ValueError('the count is at least 1')
    return f'{HOST}/visualizer/api?arkName={check_ark(ark)}&start=0&end={count}&group=0'


def image_url(uuid):
    if not UUID.fullmatch(uuid):
        raise ValueError('an image id is a uuid: ' + uuid)
    return f'{HOST}/images/{uuid}.jpg'


def scan(count, every, width, height, strip):
    """The probe indices through a register (0, every, 2*every, ... up to the last image index) and the
    header-strip box: the top band of each image, where the year or section header is written, so a
    local crop reads the date of a probe without the whole page."""
    if count < 1 or every < 1 or width < 1 or height < 1 or not 1 <= strip <= 100:
        raise ValueError('count, every, width and height must be positive and the strip a percentage from 1 to 100')
    band = max(1, round(height * strip / 100))
    return {'probes': list(range(0, count + 1, every)), 'strip': (0, 0, width, band)}


def halves(width, height, target):
    """The two page boxes (left, top, right, bottom) of a double page, and the size to scale each to."""
    if width < 2 or height < 1 or target < 1:
        raise ValueError('width, height and target must be positive')
    middle = width // 2
    size = (target, round(height * target / middle))
    return {'left': (0, 0, middle, height), 'right': (middle, 0, width, height), 'size': size}


def cmd_register(args):
    print(register_url(args.ark))
    return 0


def cmd_list(args):
    print(list_url(args.ark, args.count))
    return 0


def cmd_image(args):
    print(image_url(args.uuid))
    return 0


def cmd_scan(args):
    got = scan(args.count, args.every, args.width, args.height, args.strip)
    print('probes\t' + ' '.join(str(n) for n in got['probes']))
    print('strip\t' + ' '.join(str(n) for n in got['strip']))
    return 0


def cmd_halves(args):
    got = halves(args.width, args.height, args.target)
    print('left\t' + ' '.join(str(n) for n in got['left']))
    print('right\t' + ' '.join(str(n) for n in got['right']))
    print(f"size\t{got['size'][0]} {got['size'][1]}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-ad37', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('register', help='the page of a register, with its reference and image count')
    r.add_argument('--ark', required=True)
    r.set_defaults(fn=cmd_register)
    li = sub.add_parser('list', help='the address of the image list of a register: one entry per image, with its uuid')
    li.add_argument('--ark', required=True)
    li.add_argument('--count', type=int, default=400, help='the last image index, counted from 0; the API refuses an index past the end of the register, so ask in batches of 100 (default 400)')
    li.set_defaults(fn=cmd_list)
    im = sub.add_parser('image', help='the address of one full image')
    im.add_argument('--uuid', required=True)
    im.set_defaults(fn=cmd_image)
    ha = sub.add_parser('halves', help='the boxes to cut a double page into its two pages')
    ha.add_argument('--width', type=int, required=True)
    ha.add_argument('--height', type=int, required=True)
    ha.add_argument('--target', type=int, default=1500, help='the width to scale each page to')
    ha.set_defaults(fn=cmd_halves)
    sc = sub.add_parser('scan', help='the probe indices through a register and the header-strip box, to find a year by reading a few strips')
    sc.add_argument('--count', type=int, required=True, help='the last image index, counted from 0')
    sc.add_argument('--every', type=int, required=True, help='look at one image in every N')
    sc.add_argument('--width', type=int, required=True)
    sc.add_argument('--height', type=int, required=True)
    sc.add_argument('--strip', type=int, default=12, help='the header strip as a percentage of the image height (default 12)')
    sc.set_defaults(fn=cmd_scan)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except ValueError as exc:
        print('gwt-ad37:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
