"""One conformance fixture per provider the router knows, so a new route cannot break the others.

The router answers one question: which documented command reads this URL. It is a chain of pattern tests, so a
new provider added at the wrong place in the chain silently takes URLs from another one, and the lane that used
to work keeps failing with no test pointing at the change. This suite holds one fixture per provider, invented
except where the router matches a published reference by its exact string, and asserts three things:

- each fixture routes to its own profile and mode, and to no other provider's command;
- every provider the module's own tables can return has a fixture, so a new entry cannot land without one;
- a URL that belongs to none of them is reported as no route instead of being claimed.

Offline: the router is asked directly and no socket may be opened.
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from unittest.mock import patch

import pytest

from gwt_fetch import archive_route as route
from gwt_fetch import iiif_ad37, murcia_cite, public_iiif_meta

# (name, URL, profile, mode). The URL is invented except where the router matches a published reference by
# its exact string (the two tables below), where the fixture is the reference itself: an invented variant
# would be a different reference and would have to route as no route.
FIXTURES = [
    ("ad41-manifest", "https://www.archives41.fr/ark:/57457/vta1234abcd/manifest", "ad41",
     "lector_con_control_de_acceso"),
    ("ad37-manifest", "https://archives.touraine.fr/iiif/ark:/37621/AB12CD34EF56/manifest.json", "ad37",
     "solo_metadatos"),
    ("gallica-manifest", public_iiif_meta.BNF + "b12345678z/manifest.json", "gallica", "solo_metadatos"),
    ("mdc-manifest", public_iiif_meta.MDC + "demo01:1234/manifest.json", "mdc", "solo_metadatos"),
    ("murcia-viewer", "https://archivo.murcia.es/fondos/viewer.vm?id=1234567&view=archivo&lang=es", "murcia",
     "cita_manual"),
    ("ad72-viewer",
     "https://archives.sarthe.fr/archives-en-ligne/registres-paroissiaux-etat-civil"
     "?detail=12345&arko_default_aaaaaaaaaaaaa--modeRestit=arko_default_bbbbbbbbbbbbb"
     "#visionneuse-manual|/_recherche-api/visionneuse-infos/arko_default_aaaaaaaaaaaaa/"
     "arko_fiche_ccccccccccccc/arko_default_ddddddddddddd/image/45678/12|0|13", "ad72", "navegador"),
    ("census-1907", route.SINAR_CENSUS_1907, "archivo-nacional-chile", "catalogo"),
]

# A catalogue page and a published southern-Chile reference, one per profile those tables can return.
for (host, path), profile in sorted(route.CATALOGUE_PAGES.items()):
    FIXTURES.append((f"catalogue-{profile}", f"https://{host}{path}", profile, "catalogo"))
for url, reference in sorted(route.CHILE_SOUTH_REFERENCES.items()):
    FIXTURES.append((f"reference-{reference[0]}-{reference[2]}", url, reference[0], reference[1]))
for url, (mode, _unit) in sorted(route.CHILE_CIVIL_UNITS.items()):
    FIXTURES.append((f"civil-{url.rsplit('3:1:', 1)[-1][:8]}", url, "familysearch-chile-civil", mode))

BY_NAME = {name: (url, profile, mode) for name, url, profile, mode in FIXTURES}


def route_of(url):
    """The router's answer for one URL, with the network forbidden."""
    with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()), \
            patch("socket.create_connection", side_effect=AssertionError("must not connect")), \
            patch("socket.getaddrinfo", side_effect=AssertionError("must not resolve")):
        code = route.run(url)
    return code, json.loads(out.getvalue()) if out.getvalue() else None


@pytest.mark.parametrize("name", sorted(BY_NAME))
def test_each_provider_routes_to_its_own_profile_and_mode(name):
    url, profile, mode = BY_NAME[name]
    code, result = route_of(url)
    assert code == 0, name
    assert (result["perfil"], result["modo"]) == (profile, mode), name


@pytest.mark.parametrize("name", sorted(BY_NAME))
def test_no_fixture_is_claimed_by_another_provider(name):
    url, profile, _mode = BY_NAME[name]
    _code, result = route_of(url)
    others = {row[2] for row in FIXTURES if row[2] != profile}
    assert result["perfil"] not in others, f"{name} was claimed by {result['perfil']}"


def test_every_profile_the_tables_can_return_has_a_fixture():
    """A new catalogue page or published reference cannot land without its own fixture."""
    known = {profile for profile in route.CATALOGUE_PAGES.values()}
    known |= {reference[0] for reference in route.CHILE_SOUTH_REFERENCES.values()}
    known |= {"familysearch-chile-civil"}
    covered = {profile for _name, _url, profile, _mode in FIXTURES}
    assert known - covered == set()


def test_every_supported_profile_of_the_router_has_a_fixture():
    """The profiles the router names in its own code, so one added there is not left untested."""
    named = {"ad41", "ad37", "murcia", "ad72", "archivo-nacional-chile", "familysearch-chile-civil",
             "gallica", "mdc"}
    covered = {profile for _name, _url, profile, _mode in FIXTURES}
    assert named - covered == set()


def test_the_supported_command_is_the_one_its_fixture_expects():
    """A fixture that routes to a command is the command the router promises, not a nearby one."""
    expected = {"ad41": "gwt ad41 view", "ad37": "gwt-fetch ad37-iiif", "murcia": "gwt-fetch murcia cite",
                "gallica": "gwt-fetch archive-meta", "mdc": "gwt-fetch archive-meta"}
    for profile, command in expected.items():
        url = next(url for _name, url, one, _mode in FIXTURES if one == profile)
        _code, result = route_of(url)
        assert result["comando"] == command, profile


@pytest.mark.parametrize("url", [
    "https://example.invalid/ark:/1/manifest",
    "https://archives41.fr/ark:/57457/vta1234abcd/manifest",  # another host: the same path is not the route
    "https://archives.touraine.fr/iiif/ark:/37621/SHORT/manifest.json",
    public_iiif_meta.BNF + "b12345678z/manifest",  # no .json
])
def test_a_url_that_is_no_provider_is_no_route(url):
    code, result = route_of(url)
    assert code == 3 and result["perfil"] is None and result["modo"] == "sin_ruta", url


@pytest.mark.parametrize("url", [
    "http://www.archives41.fr/ark:/57457/vta1234abcd/manifest",  # not https
    "https://user:pass@www.archives41.fr/ark:/57457/vta1234abcd/manifest",
    "https://www.archives41.fr:8443/ark:/57457/vta1234abcd/manifest",
    "https://www.archives41.fr/ark:/57457/vta1234abcd/manifest extra",
    "https://archivo.murcia.es/fondos/viewer.vm",  # the viewer without its id is refused, not routed
])
def test_a_url_that_is_not_one_unmodified_official_address_is_refused(url):
    assert route_of(url) == (2, None)


def test_the_fixtures_are_all_different():
    urls = [url for _name, url, _profile, _mode in FIXTURES]
    assert len(urls) == len(set(urls))


def test_the_provider_patterns_still_match_their_own_shape():
    """The three patterns the router relies on, asked directly, so a tightened regex shows up here."""
    assert route.AD41_MANIFEST.fullmatch("https://www.archives41.fr/ark:/57457/vta1234abcd/manifest")
    assert iiif_ad37.MANIFEST.fullmatch("https://archives.touraine.fr/iiif/ark:/37621/AB12CD34EF56/manifest.json")
    assert public_iiif_meta.profile(public_iiif_meta.MDC + "demo01:1234/manifest.json")[0] == "mdc"
    assert murcia_cite.HOST == "archivo.murcia.es"
