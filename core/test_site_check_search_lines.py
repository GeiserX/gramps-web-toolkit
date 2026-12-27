"""Each page needs its own search title and description: the two lines a search result shows.

The guard lives in .github/scripts/site-check.py, which the Docs workflow runs; the tests live here so the
package's own test run is what kills a mutant of it.
"""
import importlib.util
from pathlib import Path
import sys
import types
import unittest

# site-check reads zensical.toml with tomllib (3.11+), which an older Python lacks; the check tested here never
# touches it, and the stub is removed again so no other test in this package sees it.
_HAVE_TOMLLIB = 'tomllib' in sys.modules
if not _HAVE_TOMLLIB:
    sys.modules['tomllib'] = types.ModuleType('tomllib')
spec = importlib.util.spec_from_file_location('site_check', Path(__file__).resolve().parents[1] / '.github' / 'scripts' / 'site-check.py')
site_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site_check)
if not _HAVE_TOMLLIB:
    del sys.modules['tomllib']

SITE = Path('/site')
INDEX = SITE / 'index.html'
GUIDE = SITE / 'guide' / 'index.html'
HOME_TITLE = 'Demo tools'
SITE_DESCRIPTION = 'The whole site.'


def page(title, description):
    head = f'<title>{title}</title>'
    if description is not None:
        head += f'<meta name="description" content="{description}">'
    return site_check.Page('<html><head>' + head + '</head><body><div class="md-content"><article>x</article>'
                           '</div></body></html>')


def check(home=None, guide=None):
    pages = {INDEX: home if home is not None else page(HOME_TITLE, SITE_DESCRIPTION),
             GUIDE: guide if guide is not None else page('Demo guide', 'How to use it.')}
    errors = set()
    site_check.check_search_lines([INDEX, GUIDE], INDEX, SITE, pages.__getitem__, SITE_DESCRIPTION, errors)
    return errors


class SearchLinesTest(unittest.TestCase):
    def test_two_pages_that_say_their_own_thing_pass(self):
        self.assertEqual(check(), set())

    def test_a_page_with_no_title_is_an_error(self):
        self.assertEqual(check(guide=page('', 'How to use it.')), {'guide/index.html: no <title>'})

    def test_a_page_with_no_description_is_an_error(self):
        self.assertEqual(check(guide=page('Demo guide', None)),
                         {'guide/index.html: no meta description (set `description:` in the front matter)'})

    def test_a_page_that_only_repeats_the_site_description_is_an_error(self):
        # it also repeats the home page's description, which is that same sentence: both lines are reported
        self.assertEqual(check(guide=page('Demo guide', SITE_DESCRIPTION)),
                         {'guide/index.html: only the site_description, not its own (set `description:` in the front matter)',
                          'guide/index.html: same description as index.html (set `description:` in the front matter)'})

    def test_two_pages_with_the_same_title_or_description_are_an_error(self):
        self.assertIn('guide/index.html: same title as index.html (set `title:` in the front matter)',
                      check(guide=page(HOME_TITLE, 'How to use it.')))
        self.assertIn('guide/index.html: same description as index.html (set `description:` in the front matter)',
                      check(guide=page('Demo guide', SITE_DESCRIPTION)))

    def test_a_home_page_titled_home_or_inicio_is_an_error(self):
        for title in ('Home - demo', 'Inicio - demo'):
            errors = check(home=page(title, SITE_DESCRIPTION))
            self.assertIn(f"index.html: the home page's title is {title!r}: set a `title:` that says what the "
                          "project does", errors)

    def test_the_home_page_may_use_the_site_description(self):
        self.assertEqual(check(home=page(HOME_TITLE, SITE_DESCRIPTION)), set())


if __name__ == '__main__':
    unittest.main()
