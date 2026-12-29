import sys, os, json, unittest
sys.path.insert(0, os.path.dirname(__file__))
from gwt_vueread import ad41, registro, fetch_ad41, montage
import hashlib


class Ad41Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = os.path.join(os.path.dirname(__file__), "fixtures", "manifest_nav1_mini.json")
        cls.mani = json.load(open(p, encoding="utf-8"))
        cls.vues = ad41.parse_manifest(cls.mani)

    def test_manifest_url(self):
        self.assertEqual(ad41.manifest_url("vta534d7def52e96"),
                         "https://www.archives41.fr/ark:/57457/vta534d7def52e96/manifest")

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
                          summary="hija de Jean Dandilieu vigneron x Genevieve(?) Cheneu",
                          persons=[("padrino", "Louis Cheneu", False), ("madrina", "Marie Dandilieu", False)],
                          doubts=["nombre de la madre"])
        line = a.line()
        self.assertIn("1737-02-08 | B | R137", line)
        self.assertIn("DUDAS: nombre de la madre", line)
        self.assertTrue(a.has_doubts())

    def test_crossed_out_is_not_data(self):
        r = registro.Registro("Naveil", "BMS 1668-1753 (4 E 158/1)", "vta534d7def52e96")
        r.add(registro.Acta(date="1737-01-07", kind="M", page="R136",
                            summary="Vincent Rouffineau x Michelle Rouilleau"))
        r.add(registro.Acta(date="1737-01-07", kind="N", page="R136",
                            summary="nombre reescrito en margen", crossed_out=True))
        self.assertEqual(len(r.data_records()), 1)
        self.assertEqual(len(r.actas), 2)  # tachado queda en la traza
        self.assertEqual(len(r.by_kind("M")), 1)

    def test_render_counts_doubts(self):
        r = registro.Registro("Naveil", "BMS 1668-1753")
        r.add(registro.Acta(date="1737", kind="S", page="R138",
                            summary="Marguerite Aubry femme de Michel Gillard, 32 a",
                            persons=[("difunta", "Marguerite Aubry", False)]))
        r.add(registro.Acta(date="1712-10-03", kind="S", page="L133",
                            summary="Louise La Touche(?) 42 a", doubts=["apellido: La Touche o La Foucher"]))
        txt = r.render()
        self.assertIn("2 actas, 1 con dudas marcadas", txt)
        self.assertIn("La Touche(?)", txt)

    def test_locator_kwargs_compatible(self):
        a = registro.Acta(date="1737-02-08", kind="B", page="R137", summary="x", doubts=["madre"])
        kw = a.locator_kwargs("Naveil", "BMS 1668-1753", vue=137)
        self.assertEqual(kw["image"], 137)
        self.assertEqual(kw["year"], 1737)
        self.assertEqual(kw["reading"], "one_image_reading")
        self.assertEqual(kw["doubts"], ["madre"])

    def test_bad_kind_raises(self):
        with self.assertRaises(ValueError):
            registro.Acta(date="1737", kind="X", page="R1", summary="x")


class SolverTests(unittest.TestCase):
    def test_solve_pow_difficulty_1(self):
        nonce, h = fetch_ad41.solve_pow("abc", 1)
        self.assertTrue(h.startswith("0"))
        self.assertEqual(h, hashlib.sha256(("abc" + str(nonce)).encode()).hexdigest())

    def test_solve_pow_is_capped(self):
        with self.assertRaises(fetch_ad41.ChallengeTooHard):
            fetch_ad41.solve_pow("abc", 64, max_nonce=1000)

    def test_user_agent_carries_the_operators_contact_when_set(self):
        ua = fetch_ad41.user_agent({"GWT_CONTACT": "ops@example.org"})
        self.assertIn("contact: ops@example.org", ua)
        self.assertNotIn("Chrome", ua)

    def test_user_agent_has_no_built_in_address(self):
        ua = fetch_ad41.user_agent({})
        self.assertNotIn("@", ua)
        self.assertNotIn("contact", ua)
        self.assertTrue(ua.endswith(")"))

    def test_pause_between_requests(self):
        import tempfile, time
        with tempfile.TemporaryDirectory() as d:
            s = fetch_ad41.Session(cookies_path=os.path.join(d, "cookies.txt"), min_pause=0.2)
            s._wait(); t = time.time(); s._wait()
            self.assertGreaterEqual(time.time() - t, 0.15)

    def test_cookies_path_without_a_directory_is_accepted(self):
        import tempfile
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                s = fetch_ad41.Session(cookies_path="cookies.txt", min_pause=0)
                self.assertEqual(s.cookies_path, "cookies.txt")
            finally:
                os.chdir(cwd)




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


class NightSessionTests(unittest.TestCase):
    """From the 2 Dec night session: the acta-reading path end to end, offline, and a pin
    for sparse vue numbering (a canvas without images is skipped but keeps its number)."""

    def test_manifest_to_registro_end_to_end(self):
        p = os.path.join(os.path.dirname(__file__), "fixtures", "manifest_nav1_mini.json")
        vues = ad41.parse_manifest(json.load(open(p, encoding="utf-8")))
        r = registro.Registro("Naveil", "BMS 1668-1753", ark="vta534d7def52e96")
        for v in vues:
            r.add(registro.Acta(date="1737", kind="B", page=f"R{v.index}",
                                summary=f"acta leida de la vue {v.index}"))
        txt = r.render()
        self.assertIn("ark vta534d7def52e96", txt)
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


if __name__ == "__main__":
    unittest.main()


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


class HeaderStripTests(unittest.TestCase):
    def test_header_region_keeps_the_measured_strip_on_a_matching_vue(self):
        self.assertEqual(ad41.header_region(1757, 2600), (0, 30, 1757, 240))

    def test_header_region_scales_with_the_vue(self):
        x, y, w, h = ad41.header_region(878, 1300)
        self.assertEqual((x, w), (0, 878))
        self.assertEqual((y, h), (15, 120))

    def test_header_region_is_clipped_to_a_short_vue(self):
        x, y, w, h = ad41.header_region(1757, 200)
        self.assertLessEqual(y + h, 200)

    def test_region_url_asks_the_server_for_the_cut(self):
        url = ad41.region_url("https://example.invalid/iiif/unit/unit_0001.jpg", (0, 30, 1757, 240))
        self.assertEqual(url, "https://example.invalid/iiif/unit/unit_0001.jpg/0,30,1757,240/1400,/0/default.jpg")

    def test_eight_strips_in_one_column_is_one_sheet(self):
        self.assertEqual(montage.grid_cells(8, 1, 8), [list(range(8))])
