import sys, os, json, unittest
sys.path.insert(0, os.path.dirname(__file__))
from gwt_vueread import ad41, registro, montage
from pathlib import Path


class Ad41Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(__file__), "fixtures", "manifest_nav1_mini.json")
        cls.mani = json.loads(Path(p).read_text(encoding="utf-8"))
        cls.vues = ad41.parse_manifest(cls.mani)

    def test_manifest_url(self):
        self.assertEqual(ad41.manifest_url("vtaEXAMPLE"),
                         "https://www.archives41.fr/ark:/57457/vtaEXAMPLE/manifest")

    def test_parse_manifest_counts_and_labels(self):
        self.assertEqual(len(self.vues), 3)
        self.assertEqual(self.vues[0].index, 1)
        self.assertIn("Image 1", self.vues[0].label)
        self.assertTrue(self.vues[0].image_url.startswith("https://"))

    def test_vue_image_url_one_based(self):
        self.assertEqual(ad41.vue_image_url(self.vues, 2), self.vues[1].image_url)
        with self.assertRaises(IndexError):
            ad41.vue_image_url(self.vues, 99)

    def test_parse_manifest_rejects_v3(self):
        with self.assertRaises(ValueError):
            ad41.parse_manifest({"items": []})

    def test_page_halves(self):
        halves = ad41.page_halves(3699, 2252)
        self.assertEqual(halves["L"], (0, 0, 1849, 2252))
        self.assertEqual(halves["R"], (1849, 0, 3699, 2252))

    def test_fit_width(self):
        self.assertEqual(ad41.fit_width((1849, 0, 3699, 2252), 891), (891, 1084))


class RegistroTests(unittest.TestCase):
    def test_line_marks_doubt_and_keeps_it(self):
        a = registro.Acta(date="1737-02-08", kind="B", page="R137",
                          summary="hija de Jean Zorvalo vigneron x Genevieve(?) Brin",
                          persons=[("padrino", "Louis Brin", False), ("madrina", "Marie Zorvalo", False)],
                          doubts=["nombre de la madre"])
        line = a.line()
        self.assertIn("1737-02-08 | B | R137", line)
        self.assertIn("DUDAS: nombre de la madre", line)
        self.assertTrue(a.has_doubts())

    def test_crossed_out_is_not_data(self):
        r = registro.Registro("Exempleville", "BMS 1668-1753 (TEST/1)", "vtaEXAMPLE")
        r.add(registro.Acta(date="1737-01-07", kind="M", page="R136",
                            summary="Vincent Zorvalo x Michelle Quirell"))
        r.add(registro.Acta(date="1737-01-07", kind="N", page="R136",
                            summary="nombre reescrito en margen", crossed_out=True))
        self.assertEqual(len(r.data_records()), 1)
        self.assertEqual(len(r.actas), 2)  # tachado queda en la traza
        self.assertEqual(len(r.by_kind("M")), 1)

    def test_render_counts_doubts(self):
        r = registro.Registro("Exempleville", "BMS 1668-1753")
        r.add(registro.Acta(date="1737", kind="S", page="R138",
                            summary="Marguerite Zorvalo femme de Michel Brin, 32 a",
                            persons=[("difunta", "Marguerite Zorvalo", False)]))
        r.add(registro.Acta(date="1712-10-03", kind="S", page="L133",
                            summary="Louise La Ficta(?) 42 a", doubts=["apellido: La Ficta o La Fictor"]))
        txt = r.render()
        self.assertIn("2 actas, 1 con dudas marcadas", txt)
        self.assertIn("La Ficta(?)", txt)

    def test_locator_kwargs_compatible(self):
        a = registro.Acta(date="1737-02-08", kind="B", page="R137", summary="x", doubts=["madre"])
        kw = a.locator_kwargs("Exempleville", "BMS 1668-1753", vue=137)
        self.assertEqual(kw["image"], 137)
        self.assertEqual(kw["year"], 1737)
        self.assertEqual(kw["reading"], "one_image_reading")
        self.assertEqual(kw["doubts"], ["madre"])

    def test_bad_kind_raises(self):
        with self.assertRaises(ValueError):
            registro.Acta(date="1737", kind="X", page="R1", summary="x")


class VueErrorTests(unittest.TestCase):
    """Error messages that say what is wrong with the manifest or the vue asked for."""

    @staticmethod
    def manifest(canvases):
        return {"sequences": [{"canvases": canvases}]}

    def test_missing_resource_id_names_the_canvas(self):
        mani = self.manifest([{"images": [{"resource": {"@id": "https://x/1"}}]},
                              {"images": [{"resource": {}}]}])
        with self.assertRaisesRegex(ValueError, "canvas 2 has an image with no resource @id"):
            ad41.parse_manifest(mani)
        for bad in ({}, {"resource": None}, "nope"):
            with self.assertRaisesRegex(ValueError, "canvas 1"):
                ad41.parse_manifest(self.manifest([{"images": [bad]}]))

    def test_hole_in_the_numbering_is_not_reported_as_out_of_range(self):
        vues = ad41.parse_manifest(self.manifest([
            {"images": [{"resource": {"@id": "https://x/1"}}]}, {"images": []},
            {"images": [{"resource": {"@id": "https://x/3"}}]}]))
        with self.assertRaisesRegex(IndexError, "vue 2 has no image in this manifest"):
            ad41.vue_image_url(vues, 2)
        with self.assertRaisesRegex(IndexError, "vue 4 out of range 1-3"):
            ad41.vue_image_url(vues, 4)
        with self.assertRaisesRegex(IndexError, "vue 0 out of range 1-3"):
            ad41.vue_image_url(vues, 0)
        with self.assertRaisesRegex(IndexError, "no vues"):
            ad41.vue_image_url([], 1)


class OfflineWorkflowTests(unittest.TestCase):
    def test_no_page_is_not_a_reading(self):
        with self.assertRaises(ValueError):
            registro.Acta(date="1800", kind="B", page=" ", summary="test")

    def test_no_empty_boxes(self):
        with self.assertRaises(ValueError):
            ad41.page_halves(1, 2)
        with self.assertRaises(ValueError):
            ad41.fit_width((0, 0, 0, 1), 30)
        self.assertEqual(ad41.fit_width((0, 0, 200, 1), 30), (30, 1))
        self.assertEqual(ad41.margin_boxes(2, 1)["gutter"], (0, 0, 2, 1))

    def test_manifest_to_registro_end_to_end(self):
        p = os.path.join(os.path.dirname(__file__), "fixtures", "manifest_nav1_mini.json")
        vues = ad41.parse_manifest(json.loads(Path(p).read_text(encoding="utf-8")))
        r = registro.Registro("Exempleville", "BMS 1668-1753", ark="vtaEXAMPLE")
        for v in vues:
            r.add(registro.Acta(date="1737", kind="B", page=f"R{v.index}",
                                summary=f"acta leida de la vue {v.index}"))
        txt = r.render()
        self.assertIn("ark vtaEXAMPLE", txt)
        for v in vues:
            self.assertIn(f"R{v.index}", txt)
        self.assertIn(f"({len(vues)} actas, 0 con dudas marcadas)", txt)

    def test_sparse_vue_numbering_pin(self):
        # PIN: a canvas without images is skipped, so indices can have holes; asking for a
        # hole raises IndexError. The error text may say "range 1-N" even with holes: that
        # wording nit stays unpinned on purpose so it can be fixed freely.
        mani = {"sequences": [{"canvases": [
            {"label": "Image 1", "images": [{"resource": {"@id": "https://x/1"}}], "@id": "c1"},
            {"label": "Image 2"},  # no images: skipped, index 2 becomes a hole
            {"label": "Image 3", "images": [{"resource": {"@id": "https://x/3"}}], "@id": "c3"},
        ]}]}
        vues = ad41.parse_manifest(mani)
        self.assertEqual([v.index for v in vues], [1, 3])
        self.assertEqual(ad41.vue_image_url(vues, 3), "https://x/3")
        with self.assertRaises(IndexError):
            ad41.vue_image_url(vues, 2)


class Ad41MarginTests(unittest.TestCase):
    def test_margin_boxes_default(self):
        m = ad41.margin_boxes(3699, 2252)
        self.assertEqual(m["L"], (0, 0, 296, 2252))
        self.assertEqual(m["R"], (3403, 0, 3699, 2252))
        self.assertEqual(m["gutter"], (1775, 0, 1923, 2252))

    def test_margin_boxes_never_cross_the_gutter(self):
        m = ad41.margin_boxes(100, 50, band_pct=25, gutter_pct=4)
        self.assertEqual(m["L"], (0, 0, 25, 50))
        self.assertEqual(m["R"], (75, 0, 100, 50))
        self.assertEqual(m["gutter"], (48, 0, 52, 50))

    def test_margin_boxes_rejects_bad_percentages(self):
        with self.assertRaises(ValueError):
            ad41.margin_boxes(3699, 2252, band_pct=0)
        with self.assertRaises(ValueError):
            ad41.margin_boxes(3699, 2252, band_pct=26)
        with self.assertRaises(ValueError):
            ad41.margin_boxes(3699, 2252, gutter_pct=0)
        with self.assertRaises(ValueError):
            ad41.margin_boxes(1, 2252)


try:
    from PIL import Image
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


class MontageMathTests(unittest.TestCase):
    def test_grid_cells_split_in_reading_order(self):
        self.assertEqual(montage.grid_cells(9, 2, 2), [[0, 1, 2, 3], [4, 5, 6, 7], [8]])
        self.assertEqual(montage.grid_cells(4, 2, 2), [[0, 1, 2, 3]])
        self.assertEqual(montage.grid_cells(3, 3, 1), [[0, 1, 2]])

    def test_grid_cells_refuse_nonsense(self):
        for bad in ((0, 2, 2), (4, 0, 2), (4, 2, 0), (4, -1, 2), (4, 2, -1)):
            with self.assertRaises(ValueError):
                montage.grid_cells(*bad)

    def test_fit_cell_keeps_aspect_inside_the_cell(self):
        self.assertEqual(montage.fit_cell(200, 2600, 1300, 1250), (96, 1250))   # height-bound strip
        self.assertEqual(montage.fit_cell(4000, 1000, 1300, 1250), (1300, 325))  # width-bound
        self.assertEqual(montage.fit_cell(100, 100, 1300, 1250), (200, 200))     # upscale capped at 2x
        with self.assertRaises(ValueError):
            montage.fit_cell(0, 100, 1300, 1250)


def _gray(w, h, level):
    return Image.new("L", (w, h), level)


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class MontagePixelTests(unittest.TestCase):
    def test_four_strips_make_one_2600x2500_sheet(self):
        with __import__("tempfile").TemporaryDirectory() as d:
            outs = montage.montage([_gray(100, 800, 90) for _ in range(4)], os.path.join(d, "m"))
            self.assertEqual([p.name for p in outs], ["m-1.png"])
            sheet = Image.open(outs[0])
            self.assertEqual(sheet.size, (2600, 2500))

    def test_five_strips_make_two_sheets_and_the_last_runs_short(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            outs = montage.montage([_gray(100, 800, 200) for _ in range(5)], os.path.join(d, "m"))
            self.assertEqual([p.name for p in outs], ["m-1.png", "m-2.png"])
            last = Image.open(outs[1]).convert("L")
            w, h = montage.fit_cell(100, 800, 1300, 1250)
            cell = last.crop(((1300 - w) // 2, 0, (1300 - w) // 2 + w, h))
            self.assertEqual(cell.getextrema(), (200, 200))     # top-left cell has the strip
            rest = last.crop((0, 1250, 2600, 2500))
            self.assertEqual(rest.getextrema(), (255, 255))     # the empty cells stay white

    def test_autocontrast_stretches_each_cell(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            img = _gray(100, 800, 90)
            img.putpixel((0, 0), 120)  # levels span only 90..120 before the stretch
            outs = montage.montage([img], os.path.join(d, "m"), rows=1, cols=1)
            w, h = montage.fit_cell(100, 800, 1300, 1250)
            x0, y0 = (1300 - w) // 2, (1250 - h) // 2
            cell = Image.open(outs[0]).convert("L").crop((x0, y0, x0 + w, y0 + h))
            self.assertEqual(cell.getextrema(), (0, 255))

    def test_no_autocontrast_keeps_the_levels(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            outs = montage.montage([_gray(100, 800, 90)], os.path.join(d, "m"), rows=1, cols=1,
                                   autocontrast=False)
            w, h = montage.fit_cell(100, 800, 1300, 1250)
            x0, y0 = (1300 - w) // 2, (1250 - h) // 2
            cell = Image.open(outs[0]).convert("L").crop((x0, y0, x0 + w, y0 + h))
            self.assertEqual(cell.getextrema(), (90, 90))

    def test_existing_later_sheet_stops_before_writing_the_first(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            second = Path(d, "m-2.png")
            second.write_bytes(b"previous")
            with self.assertRaises(FileExistsError):
                montage.montage([_gray(4, 8, 90)] * 2, os.path.join(d, "m"), cols=1, rows=1, cell=(4, 8))
            self.assertFalse(Path(d, "m-1.png").exists())
            self.assertEqual(second.read_bytes(), b"previous")

    def test_never_overwrites_a_montage(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            montage.montage([_gray(100, 800, 90)], os.path.join(d, "m"))
            with self.assertRaises(FileExistsError):
                montage.montage([_gray(100, 800, 90)], os.path.join(d, "m"))


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class MontageCloseTests(unittest.TestCase):
    def _close_spy(self, closed):
        real_close = Image.Image.close

        def spy(im):
            closed.append(im)
            return real_close(im)

        return spy

    def test_images_opened_from_paths_are_closed_after_the_paste(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i in range(2):
                p = os.path.join(d, f"s{i}.png")
                _gray(60, 700, 100 + i).save(p)
                paths.append(p)
            closed = []
            with mock.patch.object(Image.Image, "close", self._close_spy(closed)):
                outs = montage.montage(paths, os.path.join(d, "m"), cols=2, rows=1)
            self.assertEqual([p.name for p in outs], ["m-1.png"])
            self.assertEqual(len(closed), 2)

    def test_images_passed_as_objects_are_left_open_for_their_owner(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            imgs = [_gray(60, 700, 100), _gray(60, 700, 150)]
            closed = []
            with mock.patch.object(Image.Image, "close", self._close_spy(closed)):
                montage.montage(imgs, os.path.join(d, "m"), cols=2, rows=1)
            self.assertEqual(closed, [])
            self.assertEqual(imgs[0].getextrema(), (100, 100))  # still usable by its owner


    def test_earlier_file_is_closed_on_a_later_error(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            img = _gray(1, 1, 0)
            with mock.patch.object(Image, "open", side_effect=[img, OSError("bad image")]), \
                    mock.patch.object(img, "close") as close:
                with self.assertRaises(OSError):
                    montage.montage(["first", "bad"], os.path.join(d, "m"))
                close.assert_called_once()


class HeaderStripTests(unittest.TestCase):
    def test_header_region_keeps_the_measured_strip_on_a_matching_vue(self):
        self.assertEqual(ad41.HEADER_STRIP, (0, 30, 1757, 240))
        self.assertEqual(ad41.HEADER_WIDTH, 1400)
        self.assertEqual(ad41.header_region(1757, 2600), (0, 30, 1757, 240))

    def test_header_region_scales_with_the_vue(self):
        self.assertEqual(ad41.header_region(878, 1300), (0, 15, 878, 120))
        self.assertEqual(ad41.header_region(500, 500, strip=(100, 50, 900, 200)), (50, 25, 450, 100))

    def test_header_region_clips_to_short_and_tiny_vues_with_positive_dims(self):
        self.assertEqual(ad41.header_region(1757, 200), (0, 30, 1757, 170))
        self.assertEqual(ad41.header_region(1757, 20), (0, 19, 1757, 1))
        self.assertEqual(ad41.header_region(2, 10), (0, 0, 2, 1))
        for w, h in ((1757, 200), (1757, 20), (1757, 1), (2, 10), (1, 1)):
            x, y, rw, rh = ad41.header_region(w, h)
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)
            self.assertGreaterEqual(rw, 1)
            self.assertGreaterEqual(rh, 1)
            self.assertLessEqual(x + rw, w)
            self.assertLessEqual(y + rh, h)

    def test_header_region_rejects_non_positive_dims_and_bad_strip(self):
        for w, h in ((0, 100), (-5, 100), (100, 0), (100, -1)):
            with self.assertRaises(ValueError):
                ad41.header_region(w, h)
        for bad_strip in ((-1, 0, 10, 10), (0, -1, 10, 10), (0, 0, 0, 10), (0, 0, 10, 0)):
            with self.assertRaises(ValueError):
                ad41.header_region(100, 100, strip=bad_strip)

    def test_region_url_builds_iiif_request_and_strips_trailing_slash(self):
        url = ad41.region_url("https://example.invalid/iiif/unit/unit_0001.jpg", (0, 30, 1757, 240))
        self.assertEqual(url, "https://example.invalid/iiif/unit/unit_0001.jpg/0,30,1757,240/1400,/0/default.jpg")
        url2 = ad41.region_url("https://example.invalid/iiif/unit/unit_0001.jpg/", (0, 15, 878, 120), width=700)
        self.assertEqual(url2, "https://example.invalid/iiif/unit/unit_0001.jpg/0,15,878,120/700,/0/default.jpg")

    def test_region_url_rejects_empty_query_and_fragment(self):
        for url in ("https://example.invalid/iiif/unit.jpg?", "https://example.invalid/iiif/unit.jpg#"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "query or fragment"):
                ad41.region_url(url, (0, 30, 1757, 240))

    def test_region_url_rejects_bad_url_region_or_width(self):
        for bad_url in (
            "",
            "   ",
            "https://example.invalid/iiif/unit/unit_0001.jpg ",
            "ftp://example.invalid/iiif/unit/unit_0001.jpg",
            "not-a-url",
            "https://example.invalid",
            "https://example.invalid/iiif/unit/unit_0001.jpg?foo=1",
            "https://example.invalid/iiif/unit/unit_0001.jpg#frag",
        ):
            with self.assertRaises(ValueError, msg=bad_url):
                ad41.region_url(bad_url, (0, 30, 1757, 240))
        for bad_region in ((-1, 0, 10, 10), (0, -1, 10, 10), (0, 0, 0, 10), (0, 0, 10, 0)):
            with self.assertRaises(ValueError, msg=str(bad_region)):
                ad41.region_url("https://example.invalid/iiif/unit/unit_0001.jpg", bad_region)
        for bad_width in (0, -10):
            with self.assertRaises(ValueError):
                ad41.region_url("https://example.invalid/iiif/unit/unit_0001.jpg", (0, 30, 1757, 240), width=bad_width)

    def test_eight_strips_in_one_column_is_one_sheet(self):
        self.assertEqual(montage.grid_cells(8, 1, 8), [list(range(8))])


if __name__ == "__main__":
    unittest.main()
