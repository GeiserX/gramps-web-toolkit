"""One explicitly matched IIIF manifest, with no redirects, image requests or retry."""
from dataclasses import dataclass
import re
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request


@dataclass(frozen=True)
class ManifestPolicy:
    accepts: Callable[[str], object]
    limit: int
    accept: str
    agent: str
    name: str
    challenge_note: str


class Refused(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_manifest(policy, opener, gate, lane, url, headers=None):
    """Fetch one JSON document. The archive adapter supplies its matcher and its own gate.

    `headers` carries what the session already has and the archive asks for (a viewer cookie, for instance);
    it never replaces the policy's own headers, so the honest User-Agent and the Accept stay as they are."""
    if not policy.accepts(url):
        raise Refused('manifest URL outside this profile')
    from gwt_gate import challenge

    gate.wait(lane)
    try:
        req = Request(url, method='GET', headers={'Accept': policy.accept, 'Accept-Encoding': 'identity',
                                                 **(headers or {}),
                                                 'User-Agent': policy.agent})
        with opener.open(req, timeout=20) as response:
            if response.status != 200 or response.geturl() != url:
                raise Refused('redirect or unexpected status')
            mime = response.headers.get_content_type()
            if mime not in ('application/json', 'application/ld+json'):
                if mime == 'text/html' and challenge(response.read(65536), url):
                    gate.hit(lane, policy.challenge_note)
                raise Refused('not JSON')
            if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                raise Refused('unsupported content encoding')
            length = response.headers.get('Content-Length')
            if length is not None and (not re.fullmatch(r'[0-9]{1,12}', length) or int(length) > policy.limit):
                raise Refused('invalid content length')
            raw = response.read(policy.limit + 1)
            if len(raw) > policy.limit or (length is not None and len(raw) != int(length)):
                raise Refused('truncated or oversized manifest')
            return raw
    except HTTPError as exc:
        with exc:
            note = f'{policy.name} HTTP {exc.code}'
            if exc.code in (401, 403):
                gate.block(24, note)
            elif exc.code == 429 or (exc.code == 503 and exc.headers.get('Retry-After')):
                gate.hit(lane, note, retry_after=exc.headers.get('Retry-After'), server_date=exc.headers.get('Date'))
            blocked = exc.code == 403 and policy.name == 'AD37'
            why = ': a deliberate block; do not retry or change the User-Agent' if blocked else ''
            raise Refused(f'HTTP {exc.code}{why}') from None
    except (URLError, TimeoutError):
        raise Refused('no response') from None
