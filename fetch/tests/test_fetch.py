"""Offline tests: a fake client answers from fixtures, so nothing touches the network."""
import hashlib
import argparse
import csv
import io
import json
from pathlib import Path

import pytest

from gwt_fetch import boe, digibib, europeana, gazeta, geo, iiif, murcia, names
from gwt_fetch.store import Store, slug


class Resp:
    def __init__(self, body=b"", ctype="text/html", status=200, url=""):
        self.content = body if isinstance(body, bytes) else body.encode()
        self.headers = {"Content-Type": ctype}
        self.status_code = status
        self.ok = status < 400
        self.url = url

    @property
    def text(self):
        return self.content.decode()

    def json(self):
        return json.loads(self.content)

    def iter_content(self, n):
        yield self.content

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")

    def close(self):
        pass


class FakeClient:
    def __init__(self, routes):
        self.routes = routes  # url (or url prefix) -> Resp or callable
        self.calls = []
        self.kw = []

    def get(self, url, referer=None, stream=False, params=None, **kw):
        self.calls.append((url, referer, params))
        self.kw.append(kw)
        for key, val in self.routes.items():
            if url == key or (key.endswith("*") and url.startswith(key[:-1])):
                r = val(url, params) if callable(val) else val
                r.url = r.url or url
                return r
        return Resp(b"not found", status=404, url=url)

    def json(self, url, **kw):
        r = self.get(url, **kw)
        r.raise_for_status()
        return r.json()

    def text(self, url, **kw):
        r = self.get(url, **kw)
        r.raise_for_status()
        return r.text


def ns(**kw):
    base = dict(pages=None, labels=None, out=".", list=False)
    base.update(kw)
    return argparse.Namespace(**base)


def rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


# ---------------------------------------------------------------- store

def test_slug_folds_accents():
    assert slug("Pàgina 1 · Año") == "pagina-1-ano"
    assert slug("") == "x"


def test_store_never_overwrites_and_records_orphans(tmp_path):
    s = Store(tmp_path)
    p = s.write("0001_a", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    assert p.name == "0001_a.jpg"
    s.write("0001_a", [b"two"], "image/jpeg", "a", "http://i/1", "http://m")
    assert p.read_bytes() == b"one"
    # a finished file with no row (run died before the append) gets its row on the next run
    (tmp_path / "0002_b.jpg").write_bytes(b"x")
    s2 = Store(tmp_path)
    assert s2.done("0002_b", "b", "http://i/2", "http://m").name == "0002_b.jpg"
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_a.jpg", "0002_b.jpg"]
    assert not s2.done("0003_c", "c", "", "")


def test_store_ignores_part_files(tmp_path):
    (tmp_path / "0001_a.jpg.part").write_bytes(b"half")
    assert Store(tmp_path).find("0001_a") is None


# ---------------------------------------------------------------- iiif

V2 = {
    "@context": "http://iiif.io/api/presentation/2/context.json",
    "label": "Archivio > Comune > 1870",
    "sequences": [{"canvases": [
        {"label": "pag. 1", "images": [{"resource": {"@id": "https://img/iiif/2/A/full/full/0/default.jpg",
                                                     "service": {"@id": "https://img/iiif/2/A",
                                                                 "@context": "http://iiif.io/api/image/2/context.json"}}}]},
        {"label": "pag. 2", "images": [{"resource": {"@id": "https://img/iiif/2/B/full/full/0/default.jpg",
                                                     "service": {"@id": "https://img/iiif/2/B/"}}}]},
        {"label": "copertina", "images": [{"resource": {"@id": "https://img/static/C.jpg"}}]},
    ]}],
}
V3 = {
    "@context": "http://iiif.io/api/presentation/3/context.json",
    "label": {"es": ["Ferrol"]},
    "items": [
        {"label": {"none": ["p. 1"]}, "items": [{"items": [{"body": {
            "id": "https://api.europeana.eu/thumbnail/v2/url.json?uri=https%3A%2F%2Forig%2Fimg%3Fid%3D7&type=TEXT",
            "type": "Image"}}]}]},
        {"label": {"es": ["p. 2"]}, "items": [{"items": [{"body": {
            "id": "https://x/full.jpg", "type": "Image",
            "service": [{"id": "https://x/iiif3/Z", "type": "ImageService3"}]}}]}]},
    ],
}


def test_canvases_v2_and_candidates():
    cs = iiif.canvases(V2)
    assert [c.label for c in cs] == ["pag. 1", "pag. 2", "copertina"]
    assert iiif.candidates(cs[1])[:2] == ["https://img/iiif/2/B/full/max/0/default.jpg",
                                          "https://img/iiif/2/B/full/full/0/default.jpg"]
    assert iiif.candidates(cs[2]) == ["https://img/static/C.jpg"]


def test_canvases_v3_unwraps_europeana_thumbnail_and_v3_uses_max_only():
    cs = iiif.canvases(V3)
    assert iiif.candidates(cs[0]) == ["https://orig/img?id=7"]
    assert iiif.candidates(cs[1]) == ["https://x/iiif3/Z/full/max/0/default.jpg", "https://x/full.jpg"]


def test_select_pages_and_labels():
    cs = iiif.canvases(V2)
    assert [c.index for c in iiif.select(cs, "1,3", None)] == [1, 3]
    assert [c.index for c in iiif.select(cs, "2-", None)] == [2, 3]
    assert [c.index for c in iiif.select(cs, None, r"^pag")] == [1, 2]


def test_resolve_known_viewers():
    c = FakeClient({"https://antenati.cultura.gov.it/ark:/12657/an_ua1/": Resp(
        '<a href="https://dam-antenati.cultura.gov.it/antenati/containers/abc/manifest">x</a>')})
    assert iiif.resolve("https://antenati.cultura.gov.it/ark:/12657/an_ua1/", c) == (
        "https://dam-antenati.cultura.gov.it/antenati/containers/abc/manifest", "https://antenati.cultura.gov.it/")
    assert iiif.resolve("https://mdc.csuc.cat/digital/collection/comercUPF/id/22725", c)[0] == \
        "https://mdc.csuc.cat/iiif/2/comercUPF:22725/manifest.json"
    assert iiif.resolve("https://www.europeana.eu/es/item/2022719/abc_ent0", c)[0] == \
        "https://iiif.europeana.eu/presentation/2022719/abc_ent0/manifest"
    assert iiif.resolve("https://viewer/x?manifest=https%3A%2F%2Fm%2F1.json", c)[0] == "https://m/1.json"
    assert iiif.resolve("https://m/2.json", c)[0] == "https://m/2.json"


def test_iiif_run_falls_back_writes_manifest_and_resumes(tmp_path):
    routes = {
        "https://m/manifest": Resp(json.dumps(V2), "application/json"),
        "https://img/iiif/2/A/full/max/0/default.jpg": Resp(b"A-max", "image/jpeg"),
        "https://img/iiif/2/B/full/max/0/default.jpg": Resp(b"unavailable size", "text/html", 404),
        "https://img/iiif/2/B/full/full/0/default.jpg": Resp(b"B-full", "image/jpeg"),
        "https://img/static/C.jpg": Resp(b"blocked page", "text/html", 200),
    }
    c = FakeClient(routes)
    rc = iiif.run(ns(url="https://m/manifest", out=str(tmp_path)), c)
    assert rc == 1  # canvas 3 only answered with HTML
    got = rows(tmp_path / "manifest.tsv")
    assert [(r["file"], r["image_url"]) for r in got] == [
        ("0001_pag-1.jpg", "https://img/iiif/2/A/full/max/0/default.jpg"),
        ("0002_pag-2.jpg", "https://img/iiif/2/B/full/full/0/default.jpg")]
    assert got[0]["manifest_url"] == "https://m/manifest" and len(got[0]["sha256"]) == 64
    n = len(c.calls)
    iiif.run(ns(url="https://m/manifest", out=str(tmp_path), pages="1-2"), c)
    assert len(c.calls) == n + 1  # only the manifest again; finished files are skipped


# ---------------------------------------------------------------- digibib

def test_digibib_pages_and_challenge(tmp_path):
    base = "https://bv.example/es/catalogo_imagenes/grupo.do"
    def page(url, params):
        if "presentacion=pagina" in url:
            n = url.split("posicion=")[1].split("&")[0]
            return Resp(f"<img src=\"../catalogo_imagenes/imagen_id.do?idImagen=90{n}&formato=jpg\">")
        return Resp("<title>BV &gt; Diario 1900</title><a href='x?numPags=3'>")
    c = FakeClient({base + "*": page,
                    "https://bv.example/es/catalogo_imagenes/imagen_id.do*": Resp(b"jpg", "image/jpeg")})
    assert digibib.run(ns(url=base + "?path=5", out=str(tmp_path), pages="2-3"), c) == 0
    got = rows(tmp_path / "manifest.tsv")
    assert [r["file"] for r in got] == ["0002_p-2.jpg", "0003_p-3.jpg"]
    assert "idImagen=902&formato=jpg" in got[0]["image_url"] and got[0]["label"] == "BV > Diario 1900 p. 2"

    blocked = FakeClient({base + "*": Resp("<script>eval(function(p,a,c,k,e,d){...})</script>")})
    with pytest.raises(SystemExit, match="JavaScript challenge"):
        digibib.run(ns(url=base + "?path=5", out=str(tmp_path / "b")), blocked)


def digibib_site(answers):
    """A viewer whose pages 1, 2, ... give these images; None is a page with no image link."""
    base = "https://bv.example/es/catalogo_imagenes/"
    def view(url, params):
        if "presentacion=pagina" not in url:
            return Resp(f"<title>Diario</title><a href='x?numPags={len(answers)}'>")
        n = int(url.split("posicion=")[1].split("&")[0])
        return Resp("<p>Sin imagen</p>" if answers[n - 1] is None else f"<img src='imagen_id.do?idImagen={n}&formato=jpg'>")
    images = {f"{base}imagen_id.do?idImagen={n}&*": a for n, a in enumerate(answers, 1) if a}
    return base + "grupo.do?path=5", FakeClient({base + "grupo.do*": view, **images})


def test_digibib_resumes_without_asking_again_for_a_finished_page(tmp_path):
    good = [Resp(b"one", "image/jpeg"), Resp(b"two", "image/jpeg")]
    url, client = digibib_site(good)
    assert digibib.run(ns(url=url, out=str(tmp_path), pages="1"), client) == 0
    url, client = digibib_site(good)
    assert digibib.run(ns(url=url, out=str(tmp_path)), client) == 0
    asked = [u for u, _, _ in client.calls]
    assert len(asked) == 3 and not [u for u in asked if "posicion=1&" in u or "idImagen=1&" in u]
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_p-1.jpg", "0002_p-2.jpg"]


@pytest.mark.parametrize("bad, said", [
    (Resp(b"gone", "image/jpeg", 404), "HTTP 404 image/jpeg for"),
    (Resp("<p>Acceso denegado</p>"), "HTTP 200 text/html for"),
    (None, "no image on page 1 "),
])
def test_digibib_a_page_without_an_image_is_an_error_and_the_next_one_is_still_saved(tmp_path, capsys, bad, said):
    url, client = digibib_site([bad, Resp(b"two", "image/jpeg")])
    assert digibib.run(ns(url=url, out=str(tmp_path)), client) == 1
    assert said in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["0002_p-2.jpg", "manifest.tsv"]
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0002_p-2.jpg"]


def test_digibib_single_file_object(tmp_path):
    url = "https://arq.example/gl/catalogo_imagenes/grupo.do?path=9"
    c = FakeClient({url: Resp(b"%PDF-1.7", "application/pdf")})
    assert digibib.run(ns(url=url, out=str(tmp_path)), c) == 0
    assert (tmp_path / "0001_document.pdf").read_bytes() == b"%PDF-1.7"


# ---------------------------------------------------------------- gazeta

RESULTS = """
<ul><li class="resultado-busqueda">
  <p class="linea-pub">Dirección general de Comunicaciones.- Subasta del correo entre Betanzos y Ferrol.</p>
  <div class="datosGaz"><dl class="nosize">
    <dt>Gaceta de Madrid:</dt><dd><abbr title="número">núm.</abbr> 40, de 09/02/1870, página 2</dd>
    <dt>Departamento:</dt><dd>Ministerio de la Gobernación</dd></dl></div>
  <ul><li class="puntoPDF2"><a href="/datos/pdfs/BOE//1870/040/A00002-00002.pdf" title="Documento PDF (Ref. BOE-A-1870-1111)">PDF</a></li>
  </ul>
</li>
<li class="resultado-busqueda">
  <p class="linea-pub">Junta Calificadora.- Relación de vacantes.</p>
  <div class="datosGaz"><dl class="nosize">
    <dt>Gaceta de Madrid:</dt><dd><abbr title="número">núm.</abbr> 43, de 12/02/1890, páginas 436 a 440</dd>
    <dt>Departamento:</dt><dd>Ministerio de Guerra</dd></dl></div>
  <ul><li class="puntoPDF2"><a href="/datos/pdfs/BOE//1890/043/A00436-00440.pdf" title="Documento PDF (Ref. BOE-A-1890-910)">PDF</a></li>
  </ul>
</li></ul>"""

DOCPAGE = """<h3 class="documento-tit">Dirección general de Comunicaciones.- Subasta.</h3>
<dl><dt>Publicado en:</dt>
<dd>«Gaceta de Madrid» <abbr title="número">núm.</abbr> 40, de 9 de febrero de 1870, páginas 2 a 2</dd></dl>
<li class="puntoPDF">
  <a title="Documento PDF" href="/datos/pdfs/BOE//1870/040/A00002-00002.pdf">PDF</a></li>
<div id="textoxslt">
  <p class="parrafo">Primera línea.</p><p class="parrafo">Segunda &aacute;.</p>
</div>
<!-- #textoxslt -->"""


def test_gazeta_parse_results():
    r = gazeta.parse_results(RESULTS)
    assert r[0] == {"ref": "BOE-A-1870-1111", "date": "1870-02-09", "gazette": "Gaceta de Madrid", "number": "40",
                    "page": "2", "department": "Ministerio de la Gobernación",
                    "title": "Dirección general de Comunicaciones.- Subasta del correo entre Betanzos y Ferrol.",
                    "pdf_url": "https://www.boe.es/datos/pdfs/BOE//1870/040/A00002-00002.pdf",
                    "issue": "GMD-1870-40",
                    "issue_pdf": "https://www.boe.es/gazeta/dias/1870/02/09/pdfs/GMD-1870-40.pdf"}
    assert r[1]["page"] == "436 a 440" and r[1]["ref"] == "BOE-A-1890-910"


def test_gazeta_search_params():
    p = dict(gazeta.search_params(text="Betanzos", date_from="1870-01-01", limit=120))
    assert p["dato[4]"] == "Betanzos" and p["dato[8][0]"] == "1870-01-01" and p["page_hits"] == "200"


def test_gazeta_fetch_writes_pdf_and_html_text(tmp_path):
    c = FakeClient({gazeta.DOC + "BOE-A-1870-1111": Resp(DOCPAGE),
                    "https://www.boe.es/datos/pdfs/BOE//1870/040/A00002-00002.pdf": Resp(b"%PDF", "application/pdf")})
    assert gazeta.fetch(c, "BOE-A-1870-1111", Store(tmp_path)) == 0
    assert (tmp_path / "BOE-A-1870-1111.pdf").read_bytes() == b"%PDF"
    assert (tmp_path / "BOE-A-1870-1111_text.txt").read_text() == "Primera línea.\n\nSegunda á."
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["BOE-A-1870-1111.pdf", "BOE-A-1870-1111_text.txt"]
    assert gazeta.fetch(c, "not-a-ref", Store(tmp_path)) == 1


# ---------------------------------------------------------------- boe (modern collection)

BOE_RESULTS = """
<ul><li class="resultado-busqueda">
  <p class="linea-dem">Ministerio de Ejemplo</p>
  <p class="linea-pub">BOE 8 de 10/01/1978
   - II. Autoridades y personal</p>
  <p>Orden de 29 de diciembre de 1977 por la que se aprueba un expediente de ejemplo.</p>
  <a href="../buscar/doc.php?id=BOE-A-1978-9001" class="resultado-busqueda-link-defecto" title="Ref. BOE-A-1978-9001"></a>
  <ul><li class="puntoHTML"><a href="../buscar/doc.php?id=BOE-A-1978-9001">Más...</a></li></ul>
</li></ul></li></ul>
<ul><li class="resultado-busqueda">
  <p class="linea-pub">BOE 246 de 13/10/1979
   - V-B. Anuncios</p>
  <a href="../buscar/doc.php?id=BOE-B-1979-9002" class="resultado-busqueda-link-defecto" title="Ref. BOE-B-1979-9002"></a>
  <ul><li class="puntoHTML"><a href="../buscar/doc.php?id=BOE-B-1979-9002">Más...</a></li></ul>
</li></ul>"""

MODERN_DOC = """<h3 class="documento-tit">Orden de ejemplo.</h3>
<dl><dt>Publicado en:</dt><dd>« BOE » núm. 8, de 10 de enero de 1978, páginas 461 a 470</dd></dl>
<ul class="enlaces-doc"><li class="puntoPDF2">
  <a title="Documento PDF de la publicación original" href="/boe/dias/1978/01/10/pdfs/A00461-00470.pdf">PDF</a></li></ul>
<div id="textoxslt"> Texto no disponible. Consulte el documento PDF de esta disposición. </div>
<!-- #textoxslt -->"""


def test_boe_parse_results_with_and_without_department_and_title():
    r = boe.parse_results(BOE_RESULTS)
    assert r[0] == {"ref": "BOE-A-1978-9001", "date": "1978-01-10", "number": "8",
                    "department": "Ministerio de Ejemplo",
                    "title": "Orden de 29 de diciembre de 1977 por la que se aprueba un expediente de ejemplo.",
                    "doc_url": "https://www.boe.es/buscar/doc.php?id=BOE-A-1978-9001"}
    assert r[1]["ref"] == "BOE-B-1979-9002" and r[1]["department"] == "" and r[1]["title"] == ""


def test_boe_search_params_send_every_field_and_iso_dates():
    p = dict(boe.search_params(text='"Apellido Uno, Nombre"', date_from="1979-10-01", date_to="1979-12-31", limit=120))
    assert p["dato[3]"] == '"Apellido Uno, Nombre"' and p["campo[3]"] == "DOC"
    assert p["dato[6][0]"] == "1979-10-01" and p["dato[6][1]"] == "1979-12-31" and p["page_hits"] == "200"
    assert [p[f"dato[0][{k}]"] for k in "12345T"] == list("12345T")
    assert {"campo[1]", "campo[2]", "campo[4]", "campo[5]"} <= set(p)


def _boe_args(**kw):
    base = dict(action="search", text="x", title=None, date_from=None, date_to=None, limit=50)
    return argparse.Namespace(**{**base, **kw})


@pytest.mark.parametrize("kw", [dict(text=None), dict(date_from="1979-13-01"), dict(date_to="01/02/1980"),
                                dict(date_from="19790101"), dict(date_from="1979-W01-1"), dict(date_from="1980-01-02", date_to="1980-01-01"),
                                dict(limit=0), dict(limit=2001), dict(date_from="١٩٧٩-١٠-٠١"),
                                dict(text="   "), dict(text="x", title=" "), dict(text=None, title="\t")])
def test_boe_search_refuses_bad_arguments_with_exit_2_and_asks_nothing(kw, capsys):
    assert boe.run(_boe_args(**kw), FakeClient({})) == 2
    assert "gwt-fetch:" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["19790101", "1979-W01-1", "1979-1-05", "01/02/1980", "1979-01-05T10:00"])
def test_boe_search_names_the_format_when_a_date_is_not_written_yyyy_mm_dd(value):
    assert "written YYYY-MM-DD" in boe.problem(_boe_args(date_from=value))


def test_boe_search_says_when_a_date_is_well_written_but_does_not_exist():
    assert "that exists" in boe.problem(_boe_args(date_from="1979-02-30"))


def test_boe_search_accepts_a_one_day_range_and_the_largest_limit():
    assert boe.problem(_boe_args(date_from="1980-01-01", date_to="1980-01-01", limit=2000)) == ""


def test_boe_search_keeps_a_title_with_a_line_break_in_one_cell(capsys):
    row = {"ref": "BOE-A-1978-9001", "date": "1978-01-10", "number": "8", "department": "D",
           "title": "uno\r\ndos\ttres", "doc_url": "u"}
    assert boe.cell(row["title"]) == "uno dos tres"


def test_gazeta_fetch_reads_the_pdf_link_of_a_modern_document(tmp_path):
    c = FakeClient({gazeta.DOC + "BOE-A-1978-9001": Resp(MODERN_DOC),
                    "https://www.boe.es/boe/dias/1978/01/10/pdfs/A00461-00470.pdf": Resp(b"%PDF", "application/pdf")})
    assert boe.run(argparse.Namespace(action="fetch", refs=["BOE-A-1978-9001"], out=str(tmp_path)), c) == 0
    assert (tmp_path / "BOE-A-1978-9001.pdf").read_bytes() == b"%PDF"


# ---------------------------------------------------------------- names

NAMES_DOC = """<h3 class="documento-tit">Lista de ejemplo.</h3>
<dl><dt>Publicado en:</dt><dd>«Gaceta de Madrid» núm. 1, de 1 de enero de 1900, páginas 1 a 1</dd></dl>
<li class="puntoPDF"><a href="/datos/pdfs/BOE//1900/001/A00001-00001.pdf">PDF</a></li>
<div id="textoxslt"><p>Pedro Gómez Ruiz. Juan Ejemplo Uno, de Luis y Ana. Otro Nombre Distinto.</p></div>
<!-- #textoxslt -->"""


def test_names_queries_cover_both_orders_and_spellings_once():
    q = names.queries("Juan", "Ejemplo Uno", ["Ejenplo", "Ejémplo"])
    assert q == ['"Juan Ejemplo Uno"', '"Ejemplo Uno, Juan"', '"Juan Ejenplo Uno"', '"Ejenplo Uno, Juan"']


def test_names_person_needs_given_and_surname():
    assert names.parse_person("Juan/Ejemplo Uno") == ("Juan", "Ejemplo Uno")
    for bad in ("Juan Ejemplo", "/Ejemplo", "Juan/ "):
        with pytest.raises(ValueError):
            names.parse_person(bad)


@pytest.mark.parametrize("extra", [["--from", "1979-13-01"], ["--from", "19790101"], ["--to", "1979-02-30"],
                                   ["--from", "1980-01-01", "--to", "1979-01-01"], ["--limit", "0"],
                                   ["--limit", "99999"], ["--spell", " "]])
def test_names_refuses_bad_arguments_before_asking_the_site(extra, capsys):
    class NoNet:
        def __getattr__(self, k):
            raise AssertionError("the site was asked")
    from gwt_fetch import cli
    args = cli.parser().parse_args(["names", "Juan/Ejemplo Uno", *extra])
    assert names.run(args, NoNet()) == 2
    assert "gwt-fetch:" in capsys.readouterr().err


def test_names_person_without_surname_exits_2(capsys):
    from gwt_fetch import cli
    assert names.run(cli.parser().parse_args(["names", "Juan"]), None) == 2


def test_names_tsv_cell_stays_on_one_line(monkeypatch, tmp_path, capsys):
    from gwt_fetch import cli
    monkeypatch.setattr(names, "hits", lambda *a: iter([("boe", {"ref": "BOE-A-1-1", "date": "1970-01-01\r"})]))
    monkeypatch.setattr(names.gazeta, "fetch", lambda *a: 0)
    f = tmp_path / "BOE-A-1-1_text.txt"
    f.write_text("Juan Ejemplo Uno\r\n=SUMA(1)\tx\nmas")
    monkeypatch.setattr(names.Store, "find", lambda self, ref: f)
    args = cli.parser().parse_args(["names", "Juan/Ejemplo\tUno", "--out", str(tmp_path)])
    names.run(args, None)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and len(lines[1].split("\t")) == 6


def test_names_ocr_moved_to_the_bucket_falls_back_to_open_the_pdf(monkeypatch, tmp_path, capsys):
    from gwt_fetch import cli
    monkeypatch.setattr(names, "hits", lambda *a: iter([("boe", {"ref": "BOE-A-1-1", "date": "1970-01-01"})]))
    monkeypatch.setattr(names.gazeta, "fetch", lambda *a: 0)
    (tmp_path / "rawstore.tsv").write_text("sha256\tsize\tkey\tpath\nab\t1\tk\tBOE-A-1-1_text.txt\n")
    args = cli.parser().parse_args(["names", "Juan/Ejemplo Uno", "--out", str(tmp_path)])
    assert names.run(args, None) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 2 and out[1].endswith("(no text: open the PDF)")


def test_names_context_wants_the_given_name_next_to_the_full_surname():
    text = "Ana Ejemplo Dos, de Luis. Más abajo, Juan Éjemplo Uno, de Luis y Ana."
    assert "Juan Éjemplo Uno" in names.context(text, ["Ejemplo Uno"], "Juan")
    assert names.context("Ana Ejemplo Uno.", ["Ejemplo Uno"], "Juan").startswith("(given name not adjacent)")
    assert names.context("Nada.", ["Ejemplo Uno"], "Juan") == ""


def test_names_context_accepts_the_second_order_with_separators():
    assert names.context("Ejemplo Uno, Juan.", ["Ejemplo Uno"], "Juan").startswith("Ejemplo Uno, Juan")
    assert names.context("Ejemplo   Uno ,  Juan", ["Ejemplo Uno"], "Juan") == "Ejemplo Uno , Juan"


def test_names_context_is_not_fooled_by_a_longer_word_or_a_longer_surname():
    cx = lambda text: names.context(text, ["Ejemplo Uno"], "Juan")
    assert cx("Juanita Ejemplo Uno.") == "(given name not adjacent) Juanita Ejemplo Uno."
    assert cx("Juan Ejemplote Uno.") == ""
    assert cx("Juan Ejemplo Unos.") == ""
    assert cx("Pedro Juan Ejemplo Dos.") == ""
    assert cx("Rejuan Ejemplo Uno.") == "(given name not adjacent) Rejuan Ejemplo Uno."


def test_names_context_prefers_the_whole_word_match_even_when_it_is_further_away():
    text = "Juanita Ejemplo Uno. " + "lejos " * 60 + "Juan Ejemplo Uno, de Luis."
    out = names.context(text, ["Ejemplo Uno"], "Juan")
    assert "lejos" in out and "Juan Ejemplo Uno, de Luis" in out and "Juanita" not in out


def test_names_run_merges_sources_prints_context_and_flags_no_proof(tmp_path, capsys):
    hit = lambda url, params: Resp(RESULTS.replace("Betanzos", "x")) if dict(params)["dato[4]"] == '"Juan Ejemplo Uno"' else Resp("")
    c = FakeClient({gazeta.SEARCH: hit, boe.SEARCH: Resp(""),
                    gazeta.DOC + "BOE-A-1870-1111": Resp(NAMES_DOC.replace("1900/001/A00001-00001", "1870/040/A00002-00002")),
                    "https://www.boe.es/datos/pdfs/BOE//1870/040/A00002-00002.pdf": Resp(b"%PDF", "application/pdf")})
    c.routes[gazeta.DOC + "BOE-A-1890-910"] = Resp("<html></html>")
    args = argparse.Namespace(person=["Juan/Ejemplo Uno"], spell=[], source=["gazeta", "boe"], date_from=None,
                              date_to=None, limit=50, out=str(tmp_path))
    names.run(args, c)
    out, err = capsys.readouterr()
    rows_ = [l.split("\t") for l in out.strip().splitlines()[1:]]
    first = [r for r in rows_ if r[1] == "BOE-A-1870-1111"][0]
    assert first[3] == "gazeta" and "Juan Ejemplo Uno, de Luis y Ana" in first[5]
    assert "not proof of kinship" in err


# ---------------------------------------------------------------- europeana

def test_europeana_skips_without_key(monkeypatch, capsys):
    monkeypatch.delenv("EUROPEANA_KEY", raising=False)
    assert europeana.run(argparse.Namespace(query="x"), FakeClient({})) == 0
    assert "EUROPEANA_KEY is not set" in capsys.readouterr().err


def test_europeana_params_and_row():
    p = europeana.params("k", "Ferrol", "Hispana", None, None, "1800", None, True, 20)
    assert ("qf", 'PROVIDER:"Hispana"') in p and ("qf", "YEAR:[1800 TO *]") in p
    assert ("qf", "sv_dcterms_conformsTo:*iiif*") in p
    r = europeana.row({"id": "/2022706/abc", "title": ["Le Ferrol"], "dataProvider": ["Galiciana"], "year": ["1880"]})
    assert r["manifest"] == "https://iiif.europeana.eu/presentation/2022706/abc/manifest"
    assert r["title"] == "Le Ferrol"


def test_europeana_default_provider_is_any():
    from gwt_fetch import cli
    args = cli.parser().parse_args(["europeana", "Ferrol"])
    assert args.provider == "any"
    p = europeana.params("k", "Ferrol", None, None, None, None, None, False, 20)
    assert not any(v.startswith("PROVIDER:") for k, v in p if k == "qf")


def test_europeana_run_prints_tsv(monkeypatch, capsys):
    monkeypatch.setenv("EUROPEANA_KEY", "k")
    body = {"success": True, "totalResults": 1, "items": [{"id": "/1/a", "title": ["T"]}]}
    c = FakeClient({europeana.API: Resp(json.dumps(body), "application/json")})
    args = argparse.Namespace(query="q", provider="Hispana", data_provider=None, country=None,
                              year_from=None, year_to=None, iiif_only=False, rows=5)
    assert europeana.run(args, c) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("id\ttitle") and out[1].startswith("/1/a\tT")


# ---------------------------------------------------------------- geo

def test_geo_filters_types_and_province():
    cands = [
        {"id": "1", "type": "callejero", "address": "RUA X", "muni": "Betanzos", "muniCode": "15009", "province": "A Coruña"},
        {"id": "15009", "type": "Municipio", "address": "Betanzos, A Coruña", "muni": "Betanzos",
         "muniCode": "15009", "province": "A Coruña"},
        {"id": "99", "type": "Municipio", "address": "Betanzos, Lugo", "muni": "Betanzos", "muniCode": "27000",
         "province": "Lugo"},
    ]
    c = FakeClient({geo.API + "/candidates": Resp(json.dumps(cands), "application/json"),
                    geo.API + "/find": Resp(json.dumps({"lat": 43.2752331, "lng": -8.2231386}), "application/json")})
    out = geo.geocode(c, "Betanzos", ["Municipio"], province="a coruna")
    assert out == [{"query": "Betanzos", "type": "Municipio", "name": "Betanzos, A Coruña", "municipality": "Betanzos",
                    "ine_code": "15009", "province": "A Coruña", "lat": "43.275233", "lng": "-8.223139",
                    "cartociudad_id": "15009"}]


# ---- touraine (Archives d'Indre-et-Loire): invented arks and pages, no network ----
from gwt_fetch import touraine  # noqa: E402

UUID_A = "11111111-2222-3333-4444-%012d"
TOUR_RESULTS = """
<ul><li class="element-list"><a href="https://archives.touraine.fr/ark:/37621/abc123def">x</a>
<h2> <span>Commune &amp; Test, naissances 1793-1802</span></h2>
<h3>Date</h3> <p><span>1793-1802</span></p><p class="referenceCodes">6NUM8/999/001</p></li>
<li class="element-list"><h2><span>no link here</span></h2></li>
<li class="element-list"><a href="/ark:/37621/zzz999yyy">y</a><h2><span>=cmd|calc</span></h2></li></ul>
"""


def visualizer(total, error="Invalid request: group index or ArkName or start/end boundaries values are not valid"):
    def answer(url, params):
        s, e = int(params["start"]), int(params["end"])
        if e >= total or s >= total:
            return Resp(json.dumps(error), "application/json", status=400)
        return Resp(json.dumps({str(n): {"url": f"{touraine.BASE}/ark:/37621/abc123def/{UUID_A % (n + 1)}"}
                                for n in range(s, e + 1)}), "application/json")
    return answer


def test_touraine_parse_results_keeps_links_and_neutralises_formulas():
    rows = touraine.parse_results(TOUR_RESULTS)
    assert [r["ark"] for r in rows] == ["abc123def", "zzz999yyy"]
    assert rows[0] == {"ark": "abc123def", "title": "Commune & Test, naissances 1793-1802",
                       "date": "1793-1802", "cote": "6NUM8/999/001"}
    assert rows[1]["title"] == "'=cmd|calc"


@pytest.mark.parametrize("total", [0, 1, 99, 100, 101, 250, 300])
def test_touraine_list_pages_finds_the_exact_end(total):
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(total)})
    pages = touraine.list_pages(c, "abc123def")
    assert sorted(pages) == list(range(1, total + 1))


def test_touraine_edepot_is_reported_not_guessed():
    c = FakeClient({touraine.BASE + "/visualizer/api": Resp('"Group with index 0 not found"', status=400)})
    with pytest.raises(touraine.Edepot):
        touraine.list_pages(c, "abc123def")


def test_touraine_parse_range():
    assert touraine.parse_range("1-3,9,12-", 14) == [1, 2, 3, 9, 12, 13, 14]
    assert touraine.parse_range(None, 3) == [1, 2, 3]
    assert touraine.parse_range("5-99", 7) == [5, 6, 7]
    for bad in ("x", "-", "1,,2"):
        with pytest.raises(ValueError):
            touraine.parse_range(bad, 10)


def test_touraine_clips_before_enumerating_out_of_bounds_ranges(monkeypatch):
    bounds = []

    def checked_range(start, stop):
        bounds.append((start, stop))
        assert len(range(start, stop)) <= 7
        return range(start, stop)

    monkeypatch.setattr(touraine, 'range', checked_range, raising=False)
    assert touraine.parse_range('0-1000000000,2-4,6-,24-30,7,0', 7) == list(range(1, 8))
    assert bounds[0] == (1, 8)
    assert touraine.parse_range('1-1000000000', 0) == []
    assert touraine.parse_range('7-2,10-,0,18', 7) == []


def _targs(tmp_path, **kw):
    base = dict(action="pages", ark="abc123def", pages=None, max=30, out=str(tmp_path), list=False)
    base.update(kw)
    return argparse.Namespace(**base)


def test_touraine_pages_list_prints_numbers_and_uuids(tmp_path, capsys):
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(5)})
    assert touraine.run(_targs(tmp_path, list=True, pages="2-3"), c) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [l.split("\t")[0] for l in lines] == ["2", "3"] and lines[0].endswith(UUID_A % 2)
    assert not list(tmp_path.iterdir())


def test_touraine_refuses_to_download_a_whole_register(tmp_path, capsys):
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(200)})
    assert touraine.run(_targs(tmp_path), c) == 2
    assert "more than --max 30" in capsys.readouterr().err
    assert not [u for u, *_ in c.calls if "/images/" in u]


def test_touraine_downloads_selected_pages_with_manifest_and_resumes(tmp_path):
    routes = {touraine.BASE + "/visualizer/api": visualizer(5),
              touraine.BASE + "/images/*": Resp(b"\xff\xd8jpeg", "image/jpeg")}
    c = FakeClient(routes)
    assert touraine.run(_targs(tmp_path, pages="1-2"), c) == 0
    rows = list(csv.DictReader(open(tmp_path / "manifest.tsv", encoding="utf-8"), delimiter="\t"))
    assert [r["file"] for r in rows] == ["abc123def_p0001.jpg", "abc123def_p0002.jpg"]
    assert rows[0]["image_url"] == f"{touraine.BASE}/images/{UUID_A % 1}.jpg"
    n = len([u for u, *_ in c.calls if "/images/" in u])
    assert touraine.run(_targs(tmp_path, pages="1-3"), c) == 0
    assert len([u for u, *_ in c.calls if "/images/" in u]) == n + 1


def _images(c):
    return [u for u, *_ in c.calls if "/images/" in u]


@pytest.mark.parametrize("answer", [Resp("<html>challenge</html>", "text/html"), Resp("", "text/html", status=403),
                                    Resp("", "text/html", status=429), Resp("", "text/html", status=302),
                                    Resp("x", "image/jpeg", status=500)])
def test_touraine_any_refusal_on_an_image_stops_the_whole_run(tmp_path, answer):
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(5), touraine.BASE + "/images/*": answer})
    assert touraine.run(_targs(tmp_path), c) == 1
    assert len(_images(c)) == 1  # the first page was refused: no second page is asked for
    assert not list(tmp_path.glob("*.jpg"))


def test_touraine_a_refusal_on_page_3_keeps_the_first_two_and_asks_for_no_page_4(tmp_path):
    def image(url, params):
        return Resp(b"jpeg", "image/jpeg") if UUID_A % 3 not in url else Resp("", "text/html", status=403)
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(6), touraine.BASE + "/images/*": image})
    assert touraine.run(_targs(tmp_path), c) == 1
    assert sorted(p.name for p in tmp_path.glob("*.jpg")) == ["abc123def_p0001.jpg", "abc123def_p0002.jpg"]
    assert len(_images(c)) == 3


def test_touraine_requests_follow_no_redirect_and_are_never_retried(tmp_path):
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(1), touraine.BASE + "/images/*": Resp(b"j", "image/jpeg")})
    touraine.run(_targs(tmp_path), c)
    assert c.kw and all(k.get("allow_redirects") is False for k in c.kw)
    assert c.retries == 0


@pytest.mark.parametrize("answer", [Resp('"Access denied"', "application/json", status=403),
                                    Resp('"Internal error"', "application/json", status=500),
                                    Resp('"Access denied"', "application/json", status=200),
                                    Resp("<html>challenge</html>", "text/html"),
                                    Resp('"Invalid request: something else"', "application/json", status=400),
                                    Resp("{}", "application/json", status=302)])
def test_touraine_only_the_exact_end_message_with_status_400_is_the_end(tmp_path, answer, capsys):
    c = FakeClient({touraine.BASE + "/visualizer/api": answer})
    assert touraine.run(_targs(tmp_path, list=True), c) == 1
    assert "stopped" in capsys.readouterr().err


def test_touraine_a_refused_search_stops(capsys):
    c = FakeClient({touraine.BASE + "/search/results": Resp("<html>anubis</html>", "text/html", status=403)})
    assert touraine.run(argparse.Namespace(action="search", query="x", start=0, limit=5), c) == 1


def test_touraine_max_cannot_be_raised_above_30():
    from gwt_fetch.cli import parser
    assert parser().parse_args(["touraine", "pages", "abc123def", "--max", "30"]).max == 30
    for bad in ("31", "0", "-1", "9999"):
        with pytest.raises(SystemExit):
            parser().parse_args(["touraine", "pages", "abc123def", "--max", bad])


def test_touraine_rejects_an_ark_that_could_change_the_url(tmp_path, capsys):
    c = FakeClient({})
    assert touraine.run(_targs(tmp_path, ark="../x?y=1"), c) == 2
    assert not c.calls


def test_touraine_never_goes_faster_than_one_request_a_second(tmp_path):
    class Slow(FakeClient):
        delay = 0.0
    c = Slow({touraine.BASE + "/visualizer/api": visualizer(1)})
    touraine.run(_targs(tmp_path, list=True), c)
    assert c.delay == 1.0


def test_touraine_search_prints_tsv_with_a_header(capsys):
    c = FakeClient({touraine.BASE + "/search/results": Resp(TOUR_RESULTS)})
    assert touraine.run(argparse.Namespace(action="search", query="Commune 1793", start=0, limit=1), c) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "ark\ttitle\tdate\tcote" and len(out) == 2
    assert c.calls[0][2]["scope"] == "archival"


def test_touraine_a_server_error_is_an_error_not_the_end_of_the_register():
    c = FakeClient({touraine.BASE + "/visualizer/api": Resp("<html>oops</html>", status=500)})
    with pytest.raises(touraine.Blocked):
        touraine.list_pages(c, "abc123def")


def test_touraine_run_itself_caps_a_huge_max_at_30(tmp_path, capsys):
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(100)})
    assert touraine.run(_targs(tmp_path, max=500), c) == 2
    assert not _images(c)


@pytest.mark.parametrize("status", [403, 500, 200])
def test_touraine_the_end_message_counts_only_with_status_400(tmp_path, status, capsys):
    end = Resp(json.dumps(touraine.END_OF_REGISTER), "application/json", status=status)
    c = FakeClient({touraine.BASE + "/visualizer/api": end})
    assert touraine.run(_targs(tmp_path, list=True), c) == 1
    assert "stopped" in capsys.readouterr().err


ERROR_BOX = "<html><div class='mensabox'>Los valores de b\u00fasqueda enviados son incorrectos</div></html>"


def test_boe_search_error_box_is_an_error_and_not_zero_results(capsys):
    c = FakeClient({boe.SEARCH: Resp(ERROR_BOX)})
    assert boe.run(_boe_args(), c) == 2
    cap = capsys.readouterr()
    assert "refused" in cap.err and "result(s)" not in cap.err and cap.out == ""


def test_boe_search_page_without_results_and_without_the_box_is_still_zero(capsys):
    assert boe.run(_boe_args(), FakeClient({boe.SEARCH: Resp("<html>nada</html>")})) == 0
    assert "0 result(s)" in capsys.readouterr().err



def test_names_error_box_and_arabic_digits_and_blank_spelling_exit_2(capsys):
    from gwt_fetch import cli
    c = FakeClient({boe.SEARCH: Resp(ERROR_BOX), gazeta.SEARCH: Resp("<html></html>")})
    args = cli.parser().parse_args(["names", "Juan/Ejemplo Uno", "--source", "boe"])
    assert names.run(args, c) == 2
    bad = cli.parser().parse_args(["names", "Juan/Ejemplo Uno", "--from", "١٩٧٩-١٠-٠١"])
    assert names.run(bad, FakeClient({})) == 2
ERROR_BOX_REAL = ('<div class="mensajeError"><p>Los valores de b&amp;uacute;squeda enviados son incorrectos.</p></div>'
                  '<div>Los valores de b&uacute;squeda enviados son incorrectos</div>')


@pytest.mark.parametrize("page", [ERROR_BOX_REAL, ERROR_BOX_REAL.split("</div>")[0], "<p>Los valores de b&uacute;squeda enviados son incorrectos</p>"])
def test_boe_search_error_box_as_the_site_writes_it_with_html_entities(page, capsys):
    assert boe.run(_boe_args(), FakeClient({boe.SEARCH: Resp(page)})) == 2
    assert "result(s)" not in capsys.readouterr().err


def test_names_error_box_with_html_entities_exits_2(capsys):
    from gwt_fetch import cli
    page = "<p>Los valores de b&amp;uacute;squeda enviados son incorrectos</p>"
    args = cli.parser().parse_args(["names", "Juan/Ejemplo Uno", "--source", "boe"])
    assert names.run(args, FakeClient({boe.SEARCH: Resp(page)})) == 2


REAL_ERROR_PAGE = Path(__file__).parent / "data" / "boe_error_unicode_date.html"


def test_boe_search_real_error_page_is_exit_2_and_not_zero_results(capsys):
    raw = REAL_ERROR_PAGE.read_bytes()  # captured from boe.es for a date written with Arabic-Indic digits
    assert hashlib.sha256(raw).hexdigest() == "f8641d405cd35d659c695a8ecdbfbf77f935a78a0723fc721bdb4c8464fa9d82"
    assert boe.run(_boe_args(), FakeClient({boe.SEARCH: Resp(raw)})) == 2
    assert "result(s)" not in capsys.readouterr().err


def test_names_real_error_page_exits_2():
    from gwt_fetch import cli
    args = cli.parser().parse_args(["names", "Juan/Ejemplo Uno", "--source", "boe"])
    assert names.run(args, FakeClient({boe.SEARCH: Resp(REAL_ERROR_PAGE.read_bytes())})) == 2


def test_names_context_reads_a_compound_given_name_with_uneven_spaces():
    ctx = names.context("... Juan Carlos Ejemplo Uno ...", ["Ejemplo Uno"], "Juan  Carlos")
    assert "Juan Carlos Ejemplo Uno" in ctx and "not adjacent" not in ctx


def test_names_context_takes_the_earlier_of_the_two_orders():
    text = "Ejemplo Uno, Juan " + "x " * 200 + "Juan Ejemplo Uno"
    assert names.context(text, ["Ejemplo Uno"], "Juan", width=10).startswith("Ejemplo Uno, Juan")
    later = "Juan Ejemplo Uno " + "x " * 200 + "Ejemplo Uno, Juan"
    assert names.context(later, ["Ejemplo Uno"], "Juan", width=10).startswith("Juan Ejemplo Uno")


def _table_row(ark, cote, date, place, kind, medias, title):
    link = f"https://archives.touraine.fr/ark:/{touraine.NAAN}/{ark}"
    return f"""<tr class="result record"><td><span class="sr-only">Résultat n°</span>1</td>
<td><div class="img image-thumbnail"><a href="/ark:/{touraine.NAAN}/{ark}/a560695b-2fdd-4b95-9fe9-1b8bd7616d98" title="Visualiser le media">
<img alt="x"></a><p class="info-list-picture"> {medias} </p></div></td>
<td><div class="ellipsis"><a href="{link}" title="Voir la notice"><h2><span>{title}</span></h2></a></div></td>
<td><span class="label">Cote</span><div class="ellipsis" title="{cote} (Cote)">{cote} (Cote)</div></td>
<td><span class="label">Date</span><div class="ellipsis" title="{date}">{date}</div></td>
<td><span class="label">Lieu</span>{place}</td>
<td><span class="label">Type de document</span><div class="ellipsis" title="{kind}">{kind}</div></td></tr>
<tr class="context" data-row="1"><td colspan="2"></td><td colspan="5"><ul class="context"><li>ctx</li></ul></td></tr>"""


TOUR_TABLE = ("<table class=\"results-table\"><tbody>"
              + _table_row("abc123def", "6NUM9/001", "1793-1802", "Exampleville", "état civil", "206 medias", "Naissances")
              + _table_row("ghi456jkl", "=2C9", "1803 (3 mai)", "-", "-", "1 media", "Registre &amp; co")
              + "</tbody></table>")


def test_touraine_parse_table_keeps_cote_and_ark_of_every_row_and_skips_context_rows():
    rows = touraine.parse_table(TOUR_TABLE)
    assert rows[0] == {"ark": "abc123def", "cote": "6NUM9/001", "date": "1793-1802", "place": "Exampleville",
                       "kind": "état civil", "medias": "206", "title": "Naissances"}
    assert rows[1]["cote"] == "'=2C9" and rows[1]["place"] == "" and rows[1]["kind"] == "" and rows[1]["medias"] == "1"  # formula neutralised
    assert rows[1]["title"] == "Registre & co" and len(rows) == 2


def test_touraine_search_table_asks_for_table_mode_sorted_by_cote():
    c = FakeClient({touraine.BASE + "/search/results": Resp(TOUR_TABLE)})
    assert len(touraine.search_table(c, "Exampleville", page=3, per_page=40)) == 2
    params = c.calls[0][2]
    assert params == {"q": "Exampleville", "scope": "archival", "mode": "table", "sort": "referencecode_asc",
                      "resultsPerPage": 40, "page": 3}


def _tour_args(**kw):
    base = dict(action="search", query="Exampleville", start=None, limit=None, table=True, page=None, per_page=None)
    return argparse.Namespace(**{**base, **kw})


def test_touraine_search_table_prints_tsv_and_names_the_next_page(capsys):
    c = FakeClient({touraine.BASE + "/search/results": Resp(TOUR_TABLE)})
    assert touraine.run(_tour_args(page=2), c) == 0
    cap = capsys.readouterr()
    lines = cap.out.splitlines()
    assert lines[0] == "\t".join(touraine.TABLE_COLUMNS) and lines[1].split("\t")[:2] == ["abc123def", "6NUM9/001"]
    assert all(len(l.split("\t")) == 7 for l in lines) and "--page 3" in cap.err


@pytest.mark.parametrize("kw", [dict(page=0), dict(page=-2), dict(table=False, page=2), dict(table=False, per_page=40),
                                dict(start=80), dict(limit=10),
                                dict(table=False, page=1), dict(table=False, per_page=20),  # a default value is still given
                                dict(start=0), dict(limit=80)])
def test_touraine_search_refuses_bad_options_with_exit_2_and_asks_nothing(kw, capsys):
    c = FakeClient({})
    assert touraine.run(_tour_args(**kw), c) == 2 and c.calls == []
    assert "gwt-fetch:" in capsys.readouterr().err


def test_touraine_negative_list_limit_fails_before_request(capsys):
    from types import SimpleNamespace

    class NoRequests:
        def get(self, *_args, **_kwargs):
            raise AssertionError('invalid options never make a request')

    args = SimpleNamespace(action='search', query='Tiza', table=False, limit=-1)
    assert touraine.run(args, NoRequests()) == 2
    assert capsys.readouterr() == ('', 'gwt-fetch: --limit counts from 0\n')


def test_touraine_search_list_mode_keeps_its_own_defaults_and_a_zero_limit(capsys):
    rows = "".join(f'<li class="element-list"><a href="/ark:/{touraine.NAAN}/ab{i}cdef12">x</a></li>' for i in range(3))
    c = FakeClient({touraine.BASE + "/search/results": Resp(rows)})
    assert touraine.run(_tour_args(table=False, limit=0), c) == 0
    assert capsys.readouterr().out.splitlines() == ["ark\ttitle\tdate\tcote"]
    assert touraine.run(_tour_args(table=False), c) == 0
    assert len(capsys.readouterr().out.splitlines()) == 4


@pytest.mark.parametrize("old_row", [True, False])
def test_touraine_old_shifted_or_unrecorded_file_refuses_without_relabelling(tmp_path, old_row):
    target = tmp_path / "abc123def_p0002.jpg"
    target.write_bytes(b"old verified image")
    if old_row:
        from gwt_fetch.store import Store
        Store(tmp_path).record(target, "page 2", f"{touraine.BASE}/images/{UUID_A % 3}.jpg",
                               f"{touraine.BASE}/ark:/37621/abc123def")
    before = {p.name:p.read_bytes() for p in tmp_path.iterdir()}
    c = FakeClient({touraine.BASE + "/visualizer/api": visualizer(3)})
    assert touraine.run(_targs(tmp_path, pages="1-2"), c) == 1
    assert not _images(c)
    assert {p.name:p.read_bytes() for p in tmp_path.iterdir()} == before


class Args(argparse.Namespace):
    pass


def _ns(**kw):
    base = dict(action='search', limit=5, text='x', title=None, date_from='', date_to='', gazette='',
                rows=20, provider='', year_from='', year_to='', iiif_only=False, places=[], types='town',
                province=None, page_retries=2, retry_wait=10.0, id='x', pages='1', list=False, out='x')
    base.update(kw)
    return Args(**base)


def test_gazeta_limit_bounds(capsys):
    assert gazeta.run(_ns(limit=0), None) == 2
    assert gazeta.run(_ns(limit=-3), None) == 2
    assert '--limit must be between 1' in capsys.readouterr().err


def test_europeana_rows_below_one(capsys):
    assert europeana.run(_ns(rows=0), None) == 2
    assert '--rows must be 1 or more' in capsys.readouterr().err


def test_geo_limit_below_one(capsys):
    assert geo.run(_ns(limit=0), None) == 2
    assert 'geo --limit must be 1 or more' in capsys.readouterr().err
    assert geo.geocode(None, 'x', [], limit=0) == []


def test_murcia_negative_retries_and_wait(capsys):
    assert murcia.run_pages(_ns(page_retries=-1), None) == 2
    assert murcia.run_pages(_ns(retry_wait=-1), None) == 2
    assert '--page-retries must be 0 or more' in capsys.readouterr().err


# ---------------------------------------------------------------- images that live in the bucket

def bucket_row(folder, name, data=b"x"):
    import hashlib
    sha = hashlib.sha256(data).hexdigest()
    with open(folder / "rawstore.tsv", "w", encoding="utf-8") as f:
        f.write("sha256\tsize\tkey\tpath\n")
        f.write(f"{sha}\t{len(data)}\t{sha[:2]}/{sha}/{name}\t{name}\n")


def iiif_routes():
    return {"https://m/manifest": Resp(json.dumps(V2), "application/json"),
            "https://img/iiif/2/A/full/max/0/default.jpg": Resp(b"A-max", "image/jpeg"),
            "https://img/iiif/2/B/full/max/0/default.jpg": Resp(b"B-max", "image/jpeg")}


def test_a_file_moved_to_the_bucket_is_not_fetched_again(tmp_path):
    bucket_row(tmp_path, "0001_pag-1.jpg")   # uploaded by gwt-rawstore, local copy deleted
    c = FakeClient(iiif_routes())
    assert iiif.run(ns(url="https://m/manifest", out=str(tmp_path), pages="1-2"), c) == 0
    assert "https://img/iiif/2/A/full/max/0/default.jpg" not in [u for u, *_ in c.calls]
    assert not (tmp_path / "0001_pag-1.jpg").exists() and (tmp_path / "0002_pag-2.jpg").exists()
    # positive control: without the row the same run downloads it again
    (tmp_path / "rawstore.tsv").unlink()
    c = FakeClient(iiif_routes())
    assert iiif.run(ns(url="https://m/manifest", out=str(tmp_path), pages="1-2"), c) == 0
    assert (tmp_path / "0001_pag-1.jpg").read_bytes() == b"A-max"


def test_store_finds_bucket_files_without_a_manifest_row(tmp_path):
    bucket_row(tmp_path, "0003_x.pdf")
    s = Store(tmp_path)
    assert s.done("0003_x", "x", "", "").name == "0003_x.pdf"   # no crash hashing a file that is not on disk
    assert s.find("0003") is None and s.find("0003_x.pd") is None
    assert not (tmp_path / "manifest.tsv").exists()


def test_store_find_does_not_scan_every_bucket_name(tmp_path):
    class Index(dict):
        def __iter__(self):
            pytest.fail("a lookup should not scan the entire bucket index")

        keys = values = items = __iter__

    bucket_row(tmp_path, "0001_p.jpg")
    store = Store(tmp_path)
    store.stored = Index(store.stored)
    assert store.find("0001_p").name == "0001_p.jpg"
    assert store.find("0002_p") is None


class Bucket:
    """In-memory stand-in for gwt-rawstore's S3: head() and put_file() are all put() needs."""
    def __init__(self, keeps=True):
        self.objects, self.keeps = {}, keeps

    def head(self, key):
        return self.objects.get(key) if self.keeps else None

    def put_file(self, key, path, sha, size):
        self.objects[key] = (size, sha)


def test_rawstore_flag_moves_each_download_to_the_bucket(tmp_path, monkeypatch, capsys):
    from gwt_fetch import cli

    def fake_run(args, client):
        s = Store(args.out)
        s.write("0001_a", [b"scan"], "image/jpeg", "a", "http://i/1", "http://m")
        s.write("0001_a_text", [b"words"], "text/plain", "a", "http://i/1", "http://m")
        return 0
    monkeypatch.setattr(iiif, "run", fake_run)
    bucket = Bucket()
    assert cli.main(["iiif", "https://m/manifest", "--out", str(tmp_path), "--rawstore"], bucket=bucket) == 0
    assert not (tmp_path / "0001_a.jpg").exists()           # in the bucket now
    assert (tmp_path / "0001_a_text.txt").exists()          # text stays in git
    assert len(bucket.objects) == 1
    assert Store(tmp_path).done("0001_a", "a", "", "")      # and the next run counts it as done


def test_rawstore_flag_keeps_the_file_when_the_bucket_does_not_confirm(tmp_path, monkeypatch, capsys):
    from gwt_fetch import cli
    rs = cli.rawstore_module()
    monkeypatch.setattr(rs, "WAIT", 0)
    Store(tmp_path).write("0001_a", [b"scan"], "image/jpeg", "a", "http://i/1", "http://m")
    assert cli.to_bucket(tmp_path, Bucket(keeps=False)) == 1
    assert (tmp_path / "0001_a.jpg").read_bytes() == b"scan"
    assert not (tmp_path / "rawstore.tsv").exists()
    assert "not confirmed" in capsys.readouterr().err


def scan_once(args, client):
    Store(args.out).write("0001_a", [b"scan"], "image/jpeg", "a", "http://i/1", "http://m")
    return 0


def test_rawstore_run_again_has_nothing_to_move(tmp_path):
    from gwt_fetch import cli
    scan_once(ns(out=str(tmp_path)), None)
    bucket = Bucket()
    assert cli.to_bucket(tmp_path, bucket) == 0
    assert cli.to_bucket(tmp_path, bucket) == 0   # the manifest row's file is in the bucket now, not a failure


def test_rawstore_exits_1_when_the_bucket_does_not_confirm(tmp_path, monkeypatch, capsys):
    from gwt_fetch import cli
    monkeypatch.setattr(cli.rawstore_module(), "WAIT", 0)
    monkeypatch.setattr(iiif, "run", scan_once)
    assert cli.main(["iiif", "https://m/manifest", "--out", str(tmp_path), "--rawstore"], bucket=Bucket(keeps=False)) == 1
    assert (tmp_path / "0001_a.jpg").exists()


def test_rawstore_with_list_moves_nothing(tmp_path, monkeypatch):
    from gwt_fetch import cli
    scan_once(ns(out=str(tmp_path)), None)
    monkeypatch.setattr(iiif, "run", lambda args, client: 0)
    bucket = Bucket()
    assert cli.main(["iiif", "https://m/manifest", "--out", str(tmp_path), "--list", "--rawstore"], bucket=bucket) == 0
    assert (tmp_path / "0001_a.jpg").exists() and not bucket.objects


def test_rawstore_without_bucket_config_stops_before_downloading(tmp_path, monkeypatch):
    from gwt_fetch import cli
    for k in [k for k in __import__("os").environ if k.startswith("GWT_RAWSTORE_")]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("GWT_RAWSTORE_CONFIG", str(tmp_path / "no-config"))
    ran = []
    monkeypatch.setattr(iiif, "run", lambda args, client: ran.append(1) or 0)
    with pytest.raises(SystemExit, match="missing config"):
        cli.main(["iiif", "https://m/manifest", "--out", str(tmp_path), "--rawstore"])
    assert not ran


def test_store_skips_short_rawstore_lines(tmp_path):
    bucket_row(tmp_path, "0003_x.pdf")
    with open(tmp_path / "rawstore.tsv", "a", encoding="utf-8") as f:
        f.write("\n")   # a blank line left by a hand edit
    assert Store(tmp_path).find("0003_x").name == "0003_x.pdf"


def test_rawstore_keeps_the_configured_key_prefix(tmp_path, monkeypatch):
    from gwt_fetch import cli
    rs = cli.rawstore_module()
    bucket = Bucket()
    monkeypatch.setenv("GWT_RAWSTORE_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("GWT_RAWSTORE_PREFIX", "archive/")
    monkeypatch.setattr(rs, "store_from_config", lambda cfg: bucket)
    monkeypatch.setattr(iiif, "run", scan_once)
    assert cli.main(["iiif", "https://m/manifest", "--out", str(tmp_path), "--rawstore"]) == 0
    assert [k.split("/")[0] for k in bucket.objects] == ["archive"]   # same keys as `gwt-rawstore put`


def test_store_ignores_the_rawstore_header_and_rows_from_subfolders(tmp_path):
    with open(tmp_path / "rawstore.tsv", "w", encoding="utf-8") as f:
        f.write("sha256\tsize\tkey\tpath\n")
        f.write(f"{'a' * 64}\t1\tk/0001_a.jpg\tsub/0001_a.jpg\n")   # a file in a subfolder, not this one
    s = Store(tmp_path)
    assert s.find("path") is None
    assert s.find("sub/0001_a") is None


def test_touraine_parse_range_clips_before_it_counts(monkeypatch):
    def small_range(a, b=None):
        assert b is None or b - a <= 6, f"range({a}, {b}) was built before clipping"
        return range(a) if b is None else range(a, b)
    monkeypatch.setattr(touraine, "range", small_range, raising=False)
    assert touraine.parse_range("1-1000000000", 5) == [1, 2, 3, 4, 5]   # no billion-element set on the way
    assert touraine.parse_range("0-2,4-", 5) == [1, 2, 4, 5]


def test_touraine_search_refuses_a_negative_limit_before_asking(capsys):
    c = FakeClient({})
    assert touraine.run(_tour_args(table=False, limit=-1), c) == 2 and c.calls == []
    assert "--limit counts from 0" in capsys.readouterr().err


def test_touraine_resumes_its_own_download_cut_off_before_the_row(tmp_path, monkeypatch):
    from gwt_fetch.store import Store
    routes = {touraine.BASE + "/visualizer/api": visualizer(3),
              touraine.BASE + "/images/*": Resp(b"\xff\xd8jpeg", "image/jpeg")}
    real_append = Store._append  # the row of a new file is written here, in the lock that put the file in place
    monkeypatch.setattr(Store, "_append", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):  # killed between the rename and the manifest row
        touraine._download(_targs(tmp_path, pages="1"), FakeClient(routes),
                           touraine.list_pages(FakeClient(routes), "abc123def"), [1])
    assert (tmp_path / "abc123def_p0001.jpg").exists() and not (tmp_path / "manifest.tsv").exists()
    monkeypatch.setattr(Store, "_append", real_append)
    c = FakeClient(routes)
    assert touraine.run(_targs(tmp_path, pages="1"), c) == 0
    assert not _images(c)                                      # recognised as its own, not fetched again
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["abc123def_p0001.jpg"]
    assert not list(tmp_path.glob(".*.provenance"))


def test_names_keeps_bucket_only_ocr_hit_without_fetching_it(monkeypatch, tmp_path, capsys):
    from gwt_fetch import cli

    ref = 'BOE-A-1900-999901'
    pdf, text = f'{ref}.pdf', f'{ref}_text.txt'
    manifest = tmp_path / 'rawstore.tsv'
    original = f'sha256\tsize\tkey\tpath\nxx\t4\tx\t{pdf}\nyy\t5\ty\t{text}\n'
    manifest.write_text(original, encoding='utf-8')
    assert Store(tmp_path).find(f'{ref}_text') == tmp_path / text
    doc_url = gazeta.DOC + ref
    client = FakeClient({doc_url: Resp(NAMES_DOC)})
    monkeypatch.setattr(names, 'collect', lambda *_: {'BOE-A-1900-999901': (
        'gazeta', {'date': '1900-01-01'}, 'Alma Zorvalo Quirell')})
    args = cli.parser().parse_args(['names', 'Alma/Zorvalo Quirell', '--out', str(tmp_path)])
    assert names.run(args, client) == 0
    result = capsys.readouterr()
    fields = list(csv.DictReader(io.StringIO(result.out), delimiter='\t'))
    assert len(fields) == 1 and fields[0]['ref'] == ref
    assert fields[0]['context'] == '(no text: open the PDF)'
    assert 'not proof of kinship' in result.err
    assert [url for url, *_ in client.calls] == [doc_url]
    assert {p.name for p in tmp_path.iterdir()} == {'rawstore.tsv'}
    assert manifest.read_text(encoding='utf-8') == original


def test_names_does_not_hide_other_ocr_read_errors(monkeypatch, tmp_path):
    from gwt_fetch import cli

    ref = 'BOE-A-1900-999901'
    path = tmp_path / f'{ref}_text.txt'
    path.mkdir()
    monkeypatch.setattr(names.gazeta, 'fetch', lambda *a: 0)
    monkeypatch.setattr(names, 'collect', lambda *_: {ref: (
        'gazeta', {'date': '1900-01-01'}, 'Alma Zorvalo Quirell')})
    args = cli.parser().parse_args(['names', 'Alma/Zorvalo Quirell', '--out', str(tmp_path)])
    with pytest.raises(IsADirectoryError):
        names.run(args, None)


def test_names_fold_marks_but_keep_enye_distinct():
    assert names.fold_chars("\u0301N\u0303ÉnÑ") == "ñenñ"
    assert names.fold_chars("Nu\u0301vix") == "nuvix"
    assert names.context("Zev Qina. Zev Qin\u0303a.", ["Qiña"], "Zev", width=0) == "Zev Qin\u0303a"
    assert names.context("Zev Qiña", ["Qina"], "Zev") == ""


def test_names_map_both_excerpt_edges_to_original_ocr():
    prefix = "Va\u0301le\u0301x! "
    hit = "Zu\u0301mi Qin\u0303a\u0301"
    assert names.context(prefix + hit + ".", ["Qiña"], "Zumi", width=0) == hit
    assert names.context(prefix + hit + ".", ["Qiña"], "Zumi", width=1) == " " + hit + "."
    reverse = "Qiña, Zumi\u0301"
    assert names.context(prefix + reverse + ".", ["Qin\u0303a"], "Zumi", width=0) == reverse
    assert names.context(prefix + hit + ".", ["Qiña"], "Zavu", width=0) == "(given name not adjacent) Qin\u0303a\u0301"
    assert names.context(prefix, ["\u0301"], "Zumi") == ""
