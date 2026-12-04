"""fetch_ad41: network half of the AD41 pipeline (the proof-of-work solver is
covered by offline tests; the HTTP calls are not).

www.archives41.fr sits behind an Anubis proof-of-work gate. get() solves the
challenge once, keeps the cookie jar, and downloads vues. Usage:

    from gwt_vueread import ad41, fetch_ad41
    vues = ad41.parse_manifest(fetch_ad41.get_json(ad41.manifest_url(ark)))
    fetch_ad41.download(ad41.vue_image_url(vues, 141), "nv_0141.jpg")

Stdlib only (urllib + hashlib).
"""
import hashlib
import http.cookiejar
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA_BASE = "gwt-vueread/0.1 (+https://github.com/HALCONDEORO/gramps-web-toolkit"
MAX_NONCE = 5_000_000   # hard cap on the mining loop (difficulty 4 needs ~65k)
MIN_PAUSE = 2.0         # seconds between two requests to the archive
DEFAULT_COOKIES = os.path.join(os.path.expanduser("~"), ".cache", "gwt_ad41_cookies.txt")


def user_agent(env=None):
    """An honest User-Agent: the tool and its repository, plus `contact: <address>` when the operator sets
    GWT_CONTACT, so an archive can reach whoever runs it. No address is built in."""
    contact = (os.environ if env is None else env).get("GWT_CONTACT", "").strip()
    return UA_BASE + ("; contact: " + contact if contact else "") + ")"


class ChallengeTooHard(Exception):
    pass


def solve_pow(random_data, difficulty, max_nonce=MAX_NONCE):
    """Return (nonce, hexdigest) with `difficulty` leading zeros, or raise
    ChallengeTooHard once max_nonce is reached."""
    target = "0" * difficulty
    for nonce in range(max_nonce):
        h = hashlib.sha256((random_data + str(nonce)).encode()).hexdigest()
        if h.startswith(target):
            return nonce, h
    raise ChallengeTooHard(f"no solution below nonce {max_nonce} (difficulty {difficulty})")


class Session:
    def __init__(self, cookies_path=DEFAULT_COOKIES, referer=None, min_pause=MIN_PAUSE):
        cookies_dir = os.path.dirname(cookies_path)
        if cookies_dir:  # a bare file name has no directory to make
            os.makedirs(cookies_dir, exist_ok=True)
        self.min_pause = max(float(min_pause), 0.0)
        self._last = 0.0
        self.cookies_path = cookies_path
        self.cj = http.cookiejar.MozillaCookieJar(cookies_path)
        if os.path.exists(cookies_path):
            try:
                self.cj.load(ignore_discard=True, ignore_expires=True)
            except Exception:
                pass
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj))
        self.opener.addheaders = [("User-Agent", user_agent())]
        if referer:
            self.opener.addheaders.append(("Referer", referer))

    def _solve_anubis(self, page_url, html):
        m = re.search(r'<script id="anubis_challenge" type="application/json">(.*?)</script>',
                      html, re.S)
        if not m:
            return False
        ch = json.loads(m.group(1))["challenge"]
        rid, random_data, diff = ch["id"], ch["randomData"], ch["difficulty"]
        t0 = time.time()
        nonce, h = solve_pow(random_data, diff)
        elapsed = int((time.time() - t0) * 1000)
        base = urllib.parse.urlsplit(page_url)
        pass_url = f"{base.scheme}://{base.netloc}/.within.website/x/cmd/anubis/api/pass-challenge"
        qs = urllib.parse.urlencode({"id": rid, "response": h, "nonce": str(nonce),
                                     "redir": page_url, "elapsedTime": str(elapsed)})
        self._wait()
        self.opener.open(pass_url + "?" + qs, timeout=60).read()
        self.cj.save(ignore_discard=True, ignore_expires=True)
        return True

    def _wait(self):
        left = self._last + self.min_pause - time.time()
        if left > 0:
            time.sleep(left)
        self._last = time.time()

    def get(self, url, timeout=90):
        self._wait()
        r = self.opener.open(url, timeout=timeout)
        data = r.read()
        ct = r.headers.get("Content-Type", "")
        if b"anubis_challenge" in data[:200000] and "text/html" in ct:
            self._solve_anubis(url, data.decode("utf-8", "replace"))
            self._wait()
            r = self.opener.open(url, timeout=timeout)
            data = r.read()
        return data, r.headers.get("Content-Type", "")

    def get_json(self, url):
        data, _ = self.get(url)
        return json.loads(data.decode("utf-8"))

    def download(self, url, out):
        data, ct = self.get(url)
        with open(out, "wb") as f:
            f.write(data)
        return len(data), ct
