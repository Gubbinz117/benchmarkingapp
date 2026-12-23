"""A council's profile: gaps to the median, three-year directions and unusual figures."""

from django.test import SimpleTestCase

from . import profile


class ProfileTests(SimpleTestCase):
    def test_direction_over_three_years_judged_only_by_the_aim(self):
        values = [("2020-21", 10), ("2021-22", 11), ("2022-23", 12), ("2023-24", 13)]
        up = profile.trend(values, "higher", points=False)
        self.assertEqual((up["way"], up["judged"], up["since"]), ("up", "better", "2020-21"))
        self.assertEqual(profile.trend(values, "lower", False)["judged"], "worse")
        self.assertEqual(profile.trend(values, "target", False)["judged"], "")  # no judgement
        flat = [("2020-21", 100), ("2023-24", 101)]
        self.assertEqual(profile.trend(flat, "higher", False)["way"], "flat")
        self.assertEqual(
            profile.trend([("2020-21", 70.0), ("2023-24", 70.4)], "higher", True)["way"], "flat"
        )
        self.assertIsNone(profile.trend([("2023-24", 1)], "higher", False))
        # The last three years only: the start is three before the latest.
        longer = [("2018-19", 50)] + values
        self.assertEqual(profile.trend(longer, "higher", False)["since"], "2020-21")

    def test_gap_to_the_median(self):
        found = profile.gap(8, 10, "lower", points=False)
        self.assertEqual((found["judged"], found["above"]), ("better", False))
        self.assertAlmostEqual(found["share"], -0.2)
        self.assertIsNone(profile.gap(72.0, 70.0, "higher", points=True)["share"])  # points
        self.assertIsNone(profile.gap(None, 10, "lower", False))

    def test_unusual_only_far_from_every_other_council(self):
        others = [10, 11, 9, 10, 12, 10, 11, 9, 10]
        self.assertTrue(profile.unusual(40, others + [40]))
        self.assertFalse(profile.unusual(12, others))
        self.assertFalse(profile.unusual(40, [10, 40]))  # too few councils to say
        self.assertFalse(profile.unusual(10, [10] * 9))  # no spread


class FlagTests(SimpleTestCase):
    def test_standard_symbols_in_plain_words_and_others_as_the_source_has_them(self):
        from .flags import words

        self.assertEqual(words("[c]"), "confidential")
        self.assertEqual(words("[U]"), "low reliability")
        self.assertEqual(words("[u]", "shs"), "too few answers")  # the source's own meaning
        self.assertEqual(words("*"), "marked * in the source")  # varies by publisher
        self.assertEqual(words("p"), "provisional")  # "2025 [p]", kept as p
        self.assertEqual(words(""), "")


class MapTests(SimpleTestCase):
    def test_councils_shaded_in_bands_with_no_figure_left_white(self):
        from reports.pictures import NO_FIGURE, SHADES, shaded_map

        figures = {"Fife": 10.0, "Angus": 1.0, "City of Edinburgh": 5.0, "Moray": None}
        svg, bands = shaded_map(figures, lambda v: f"{v:.0f}", own="Fife")
        self.assertEqual(len(bands), 3)  # three different figures: three bands
        self.assertIn(f'<path fill="{SHADES[-1]}" data-name="Fife" stroke="#21152b"', svg)
        self.assertIn("<title>Fife: 10</title>", svg)
        self.assertIn(f'<path fill="{NO_FIGURE}" data-name="Moray"', svg)
        self.assertIn("<title>Moray: no figure</title>", svg)
        self.assertTrue(svg.rstrip().endswith("</path></svg>"))  # Fife drawn last, on top
        self.assertEqual(shaded_map({}, str)[1], [])


class PlainWordsTests(SimpleTestCase):
    def test_the_publishers_first_sentence_without_this_indicator_measures(self):
        from silver.plain import plain

        self.assertEqual(
            plain("This indicator measures the cost (in £) per primary school pupil.\n\nMore."),
            "The cost (in £) per primary school pupil",
        )
        self.assertEqual(
            plain("This indicator provides a measure of achievement for senior phase pupils. Then"),
            "Achievement for senior phase pupils",
        )
        self.assertEqual(plain("Net Expenditure is taken from LFR02."), "")  # not what it is
        self.assertEqual(plain("This indicator shows the title.", "The title"), "")  # adds nothing
        self.assertTrue(plain("This indicator records " + "word " * 80).endswith("…"))


class AlikeTests(SimpleTestCase):
    def test_councils_ordered_by_distance_over_figures_on_one_scale(self):
        from silver.profile import alike

        names = [f"C{n}" for n in range(10)]
        figures = {
            "A": {name: float(n) for n, name in enumerate(names)},  # 0 to 9
            "B": {name: 1000.0 * n for n, name in enumerate(names)},  # same order, other units
        }
        found = alike("C5", figures)
        self.assertEqual([item["council"] for item in found[:2]], ["C4", "C6"])
        self.assertAlmostEqual(found[0]["distance"], found[1]["distance"])
        self.assertEqual(found[0]["shared"], 2)
        figures["A"]["C4"] = None  # a council with too few shared figures is left out
        del figures["B"]["C4"]
        self.assertNotIn("C4", [item["council"] for item in alike("C5", figures)])
        self.assertEqual(alike("Nowhere", figures), [])
