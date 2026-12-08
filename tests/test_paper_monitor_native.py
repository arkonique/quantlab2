"""Independent finite monitoring identities and edge-case controls."""
import math
import unittest

from quantlab import native


@unittest.skipUnless(native.available(),"Build the C++ engine")
class PaperMonitorNativeTests(unittest.TestCase):
    def run_monitor(self,**params):return native.run("paper_monitor",params)

    def test_cashflow_neutral_wealth_drawdown_and_recovery(self):
        result=self.run_monitor(unit_nav_history=[1,1.2,.9,1.1],drawdown_limit=.1)
        self.assertAlmostEqual(result["maximum_drawdown"],.25)
        self.assertAlmostEqual(result["current_drawdown"],1-1.1/1.2)
        self.assertAlmostEqual(result["time_weighted_return"],.1)
        self.assertFalse(result["alerts"])

    def test_concentration_and_freshness_boundaries(self):
        result=self.run_monitor(position_values={"ABC":600,"DEF":100},equity=1000,concentration_limit=.6,quote_ages={"ABC":100,"DEF":101},max_quote_age_seconds=100)
        self.assertEqual([(a["code"],a["symbol"]) for a in result["alerts"]],[("concentration","ABC"),("stale_quote","DEF")])

    def test_constant_baseline_detects_shifts_in_both_directions(self):
        for sign in (-1,1):
            result=self.run_monitor(reference_values=[10]*30,current_values=[10+sign]*30)
            self.assertEqual(result["drift"]["ks_statistic"],1)
            self.assertGreater(result["drift"]["psi"],.2)
            self.assertEqual(result["alerts"][0]["code"],"distribution_drift")

    def test_identical_distributions_have_zero_drift_with_ties(self):
        values=[0,1,1,2,2,2,3,3,4,5]*3
        result=self.run_monitor(reference_values=values,current_values=list(reversed(values)))
        self.assertEqual(result["drift"]["psi"],0)
        self.assertEqual(result["drift"]["ks_statistic"],0)
        self.assertFalse(result["alerts"])

    def test_psi_matches_independent_histogram_product(self):
        result=self.run_monitor(reference_values=list(range(40)),current_values=list(range(20,60)),bins=2)
        # Reference median=19.5. Lower/upper raw counts are20/20 and0/40;
        # half-count smoothing gives(20.5/41,20.5/41)and(.5/41,40.5/41).
        expected=sum((q-.5)*math.log(q/.5) for q in (.5/41,40.5/41))
        self.assertAlmostEqual(result["drift"]["psi"],expected,places=14)
        self.assertAlmostEqual(result["drift"]["ks_statistic"],.5)

    def test_insufficient_samples_are_an_explicit_alert(self):
        result=self.run_monitor(reference_values=[1]*30,current_values=[],min_samples=20)
        self.assertEqual(result["drift"]["status"],"insufficient_samples")
        self.assertEqual(result["alerts"][0]["code"],"drift_insufficient_samples")

    def test_invalid_monitoring_inputs_reject(self):
        for params in ({"unit_nav_history":[0,1]},{"unit_nav_history":[1,-1]},
                       {"position_values":{"X":20},"equity":10},{"reference_values":[1]},
                       {"quote_ages":{"X":-1}},{"drawdown_limit":0},{"concentration_limit":True}):
            with self.subTest(params=params),self.assertRaises(ValueError):self.run_monitor(**params)


if __name__=="__main__":unittest.main()
