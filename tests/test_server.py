"""Control values from the HiveLog app's own tests (test/calculations_test.dart, test/mite_threshold_test.dart,
test/mite_forecast_test.dart) and its docs/SOURCES.md, through the MCP client the way ChatGPT or Claude would call
the tools.  Run: python -m unittest discover tests"""
import asyncio
import unittest
from datetime import date

from hivelog_mcp import core as b


def call(tool, args):
    from mcp import Client

    from hivelog_mcp import server

    async def run():
        async with Client(server.server) as client:
            return await client.call_tool(tool, args)

    r = asyncio.run(run())
    return (not r.is_error, r.structured_content if not r.is_error else r.content[0].text)


class Core(unittest.TestCase):
    def test_units_and_fractions(self):
        # calculations_test.dart: '1 lb per US gallon is 0.1198 kg per litre', 'ratios are mass fractions'.
        self.assertAlmostEqual(b.LB_PER_GAL_TO_KG_PER_L, 0.119826, places=6)
        self.assertEqual(b.RATIOS["1:1"].sugar_fraction, 0.5)
        self.assertEqual(b.RATIOS["3:2"].sugar_fraction, 0.6)

    def test_syrup_makes_back_its_volume(self):
        # calculations_test.dart: 'the syrup asked for is the syrup it makes, to the drop' (25.5 gal).
        for r in b.RATIOS.values():
            litres = 25.5 * b.LITRES_PER_GALLON
            self.assertAlmostEqual(b.for_syrup(r, litres).syrup_litres, litres, places=9)

    def test_phases(self):
        # mite_threshold_test.dart: phases by month, north and six months later in the south.
        self.assertEqual([b.phase_of(m) for m in range(1, 13)],
                         ["dormant", "dormant", "increase", "increase", "increase", "peak", "peak", "decrease",
                          "decrease", "decrease", "dormant", "dormant"])
        self.assertEqual(b.phase_of(9, south=True), "increase")
        self.assertEqual(b.phase_of(1, south=True), "peak")
        self.assertEqual(b.phase_of(7, south=True), "dormant")


class Tools(unittest.TestCase):
    def test_syrup_10_litres(self):
        # calculations_test.dart: 10 L of 1:1 needs 6.14 kg sugar and 6.14 kg water and makes back 10 L.
        ok, r = call("mix_sugar_syrup_for_bees", {"ratio": "1:1", "syrup_volume": 10})
        self.assertTrue(ok, r)
        self.assertAlmostEqual(r["sugar_kg"], 6.14, delta=0.005)
        self.assertAlmostEqual(r["water_kg"], 6.14, delta=0.005)
        self.assertAlmostEqual(r["makes_litres"], 10, delta=0.01)
        self.assertIsNone(r["more"]["web_calculator"])

    def test_syrup_gallon_and_sugar(self):
        # calculations_test.dart: 1 US gallon of 2:1 holds 7.375 lb sugar, 3.688 lb water;
        # 10 kg of sugar at 2:1 takes 5 kg of water (5.009 L) and makes about 11.32 L.
        ok, r = call("mix_sugar_syrup_for_bees", {"ratio": "2:1", "syrup_volume": 1, "volume_unit": "gal"})
        self.assertTrue(ok, r)
        self.assertAlmostEqual(r["sugar_lb"], 7.375, delta=0.005)
        self.assertAlmostEqual(r["water_lb"], 3.69, delta=0.005)
        ok, r = call("mix_sugar_syrup_for_bees", {"ratio": "2:1", "sugar": 10})
        self.assertEqual(r["water_kg"], 5)
        self.assertAlmostEqual(r["water_litres"], 5.01, delta=0.005)
        self.assertAlmostEqual(r["makes_litres"], 11.32, delta=0.005)

    def test_fondant(self):
        # calculations_test.dart: 4 lb of sugar to 16 oz of water; boil 113–116 °C / 235–240 °F.
        ok, r = call("mix_sugar_syrup_for_bees", {"ratio": "fondant", "sugar": 4, "sugar_unit": "lb"})
        self.assertTrue(ok, r)
        self.assertEqual(r["water_lb"], 1)
        self.assertIn("113–116 °C", r["steps"])
        self.assertIn("235–240 °F", r["steps"])

    def test_mite_levels(self):
        # calculations_test.dart: 9 mites in 300 bees = 3 per 100, high in August (2 % line);
        # mite_threshold_test.dart: 5 in 300 high in April (1 %), moderate in August; south: moderate in April.
        cases = [(9, "2026-08-10", "north", "high", 3), (2, "2026-08-10", "north", "low", 0.67),
                 (5, "2026-08-10", "north", "moderate", 1.67), (5, "2026-04-10", "north", "high", 1.67),
                 (2, "2026-04-10", "north", "moderate", 0.67), (6, "2026-08-10", "north", "high", 2),
                 (5, "2026-04-10", "south", "moderate", 1.67)]
        for mites, day, hemi, level, pct in cases:
            ok, r = call("check_varroa_mite_count", {"mites": mites, "count_date": day, "hemisphere": hemi})
            self.assertTrue(ok, r)
            self.assertEqual(r["level"], level, (mites, day, hemi))
            self.assertAlmostEqual(r["mites_per_100_bees"], pct, delta=0.005)
        ok, r = call("check_varroa_mite_count", {"mites": 30, "sample": 3, "method": "sticky_board"})
        self.assertEqual(r["mites_per_day"], 10)
        self.assertIsNone(r["level"])

    def test_country_presets(self):
        # labels.dart MitePreset: UK 5 all year; Australia 5 per 300 bees in March–November, 9 per 300 in summer.
        ok, r = call("check_varroa_mite_count", {"mites": 12, "count_date": "2026-08-10",
                                                 "threshold_source": "gb_nbu"})
        self.assertEqual((r["threshold_per_100_bees"], r["level"]), (5, "moderate"))
        ok, r = call("check_varroa_mite_count", {"mites": 5, "count_date": "2026-05-10",
                                                 "threshold_source": "au_nvmmp"})
        self.assertEqual(r["level"], "high")
        self.assertIn("5 mites in a 300-bee sample", r["in_a_300_bee_sample"])
        ok, r = call("check_varroa_mite_count", {"mites": 5, "count_date": "2026-01-10",
                                                 "threshold_source": "au_nvmmp"})
        self.assertEqual((r["threshold_per_100_bees"], r["level"]), (3, "moderate"))

    def test_forecast(self):
        # mite_forecast_test.dart: 0.5 % on 1 June, 1 % on 29 June (400 bees) → doubling 28 days, the 2 % summer
        # line between 22 July and 6 August.
        ok, r = call("forecast_varroa_threshold_date", {
            "earlier_date": "2026-06-01", "earlier_mites": 2, "earlier_bees": 400,
            "latest_date": "2026-06-29", "latest_mites": 4, "latest_bees": 400, "today": "2026-07-01"})
        self.assertTrue(ok, r)
        self.assertEqual(r["doubling_days"], 28)
        self.assertEqual(r["reaches_threshold_from"], "2026-07-22")
        self.assertEqual(r["reaches_threshold_by"], "2026-08-06")
        # No forecast when counts fall, are too close, too far apart, over the line, or treated.
        base = {"earlier_date": "2026-06-01", "earlier_mites": 2, "earlier_bees": 400, "latest_date": "2026-06-29",
                "latest_mites": 4, "latest_bees": 400, "today": "2026-07-01"}
        for change in ({"earlier_mites": 4, "latest_mites": 2}, {"earlier_date": "2026-06-20"},
                       {"earlier_date": "2026-03-01"}, {"latest_mites": 9}, {"treated_between_or_now": True},
                       {"today": "2026-08-10"}):
            ok, msg = call("forecast_varroa_threshold_date", {**base, **change})
            self.assertFalse(ok, change)

    def test_treatment_schedules(self):
        # calculations_test.dart: Apivar from 20 Aug, out 1 Oct; Apiguard trays 20 Aug, 3 Sep, out 17 Sep;
        # Apitraz out 29 Oct; PolyVar Yellow out 22 Oct; VarroMed 20 Aug, 26 Aug, 1 Sep; Oxybee one step.
        def plan(product, **kw):
            ok, r = call("plan_varroa_treatment", {"product": product, "start": "2026-08-20", **kw})
            self.assertTrue(ok, r)
            return r

        r = plan("apivar", check_super_date="2026-10-10")
        self.assertEqual([s["day"] for s in r["steps"]], ["2026-08-20", "2026-10-01"])
        self.assertEqual(r["supers_from"], "2026-10-15")  # US label: 14 days after the strips are out
        self.assertFalse(r["super_on_date_ok"])
        self.assertTrue(plan("apivar", check_super_date="2026-10-15")["super_on_date_ok"])
        r = plan("apiguard")
        self.assertEqual([s["day"] for s in r["steps"]], ["2026-08-20", "2026-09-03", "2026-09-17"])
        self.assertEqual(r["steps"][-1]["action"], "Remove trays")
        self.assertEqual(plan("apitraz")["in_hive_until"], "2026-10-29")
        self.assertEqual(plan("polyvar_yellow")["in_hive_until"], "2026-10-22")
        self.assertEqual([s["day"] for s in plan("varromed")["steps"]], ["2026-08-20", "2026-08-26", "2026-09-01"])
        self.assertEqual(len(plan("oxybee")["steps"]), 1)
        self.assertTrue(plan("formic_pro", check_super_date="2026-08-25")["super_on_date_ok"])

    def test_limits(self):
        bad = [
            ("mix_sugar_syrup_for_bees", {"sugar": float("inf")}),
            ("mix_sugar_syrup_for_bees", {"sugar": float("nan")}),
            ("mix_sugar_syrup_for_bees", {"syrup_volume": 1e12}),
            ("mix_sugar_syrup_for_bees", {"syrup_volume": -5}),
            ("check_varroa_mite_count", {"mites": 10 ** 9}),
            ("check_varroa_mite_count", {"mites": 3, "threshold_source": "own", "own_threshold_percent": 50}),
            ("check_varroa_mite_count", {"mites": 3, "count_date": "9999-12-31"}),
            ("plan_varroa_treatment", {"product": "unicorn", "start": "2026-08-20"}),
            ("plan_varroa_treatment", {"product": "apivar", "start": "9999-12-31"}),
        ]
        for tool, args in bad:
            ok, _ = call(tool, args)
            self.assertFalse(ok, (tool, args))
        ok, msg = call("mix_sugar_syrup_for_bees", {})
        self.assertFalse(ok)
        self.assertIn("syrup_volume", msg)  # the reason reaches the model, not just "Error executing tool"
        ok, msg = call("check_varroa_mite_count", {"mites": 3, "sample": 30})
        self.assertIn("at least 100 bees", msg)


if __name__ == "__main__":
    unittest.main()
