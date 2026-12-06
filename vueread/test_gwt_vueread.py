import sys, os, json, unittest
sys.path.insert(0, os.path.dirname(__file__))
from gwt_vueread import ad41, registro, fetch_ad41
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
