"""Independent likelihood references and sparse exception-state diagnostics."""
import json
import math
import os
import subprocess
import unittest

from quantlab import native


def run(params):
    harness=os.environ.get("QUANTLAB_RISK_VALIDATION_ENGINE")
    if not harness:
        return native.run("risk_backtest",params)
    process=subprocess.run([harness],input=json.dumps({"params":params}),text=True,capture_output=True,timeout=30)
    result=json.loads(process.stdout)
    if process.returncode:
        raise ValueError(result.get("error","Risk-validation harness failed"))
    return result


def from_hits(hits, confidence=.8):
    return run({"losses":[2 if hit else 0 for hit in hits],"var_forecasts":[1]*len(hits),"confidence":confidence})


class RiskValidationTests(unittest.TestCase):
    def test_kupiec_known_rate_and_chi_square_one_survival(self):
        hits=[0,0,1,0,0,0,1,0,0,0]
        result=from_hits(hits,.8)
        self.assertEqual(result["breach_count"],2)
        self.assertAlmostEqual(result["kupiec_lr"],0,places=12)
        self.assertAlmostEqual(result["kupiec_p_value"],1,places=12)
        wrong=from_hits(hits,.95)
        expected=2*(2*math.log(.2/.05)+8*math.log(.8/.95))
        self.assertAlmostEqual(wrong["kupiec_lr"],expected,places=12)
        self.assertAlmostEqual(wrong["kupiec_p_value"],math.erfc(math.sqrt(expected/2)),places=12)

    def test_christoffersen_hand_counted_likelihood_and_joint_survival(self):
        hits=[0,0,1,1,0,1,0,0,0,1,1,1,0]
        result=from_hits(hits,.8)
        counts={(i,j):sum(a==i and b==j for a,b in zip(hits,hits[1:])) for i in (0,1) for j in (0,1)}
        self.assertEqual(result["transition_counts"],{f"n{i}{j}":count for (i,j),count in counts.items()})
        n00,n01,n10,n11=[counts[key] for key in [(0,0),(0,1),(1,0),(1,1)]]
        p01=n01/(n00+n01)
        p11=n11/(n10+n11)
        probability=(n01+n11)/(len(hits)-1)
        restricted=(n00+n10)*math.log(1-probability)+(n01+n11)*math.log(probability)
        unrestricted=n00*math.log(1-p01)+n01*math.log(p01)+n10*math.log(1-p11)+n11*math.log(p11)
        expected_ind=2*(unrestricted-restricted)
        self.assertAlmostEqual(result["independence_lr"],expected_ind,places=12)
        self.assertAlmostEqual(result["independence_p_value"],math.erfc(math.sqrt(expected_ind/2)),places=12)
        self.assertAlmostEqual(result["conditional_coverage_lr"],expected_ind+result["kupiec_lr"],places=12)
        self.assertAlmostEqual(result["conditional_coverage_p_value"],math.exp(-result["conditional_coverage_lr"]/2),places=12)

    def test_no_or_all_exceptions_use_finite_uc_limits_and_null_independence(self):
        for hits in ([0]*20,[1]*20):
            result=from_hits(hits,.95)
            expected=-2*len(hits)*math.log(.95 if hits[0]==0 else .05)
            self.assertAlmostEqual(result["kupiec_lr"],expected,places=11)
            self.assertTrue(math.isfinite(result["kupiec_p_value"]))
            self.assertFalse(result["independence_estimable"])
            self.assertIsNone(result["independence_lr"])
            self.assertIsNone(result["conditional_coverage_p_value"])
        self.assertIsNone(from_hits([0]*20)["mean_exceedance_over_var"])

    def test_sparse_transition_states_and_probability_boundaries(self):
        # Only the final observation breaches: no observed transition originating in state1.
        final_only=from_hits([0,0,0,1])
        self.assertFalse(final_only["independence_estimable"])
        self.assertIsNone(final_only["transition_probabilities"]["after_breach"])
        # Both origins are seen, but all transition outcomes are0.
        first_only=from_hits([1,0,0,0])
        self.assertFalse(first_only["independence_estimable"])
        self.assertIsNone(first_only["conditional_coverage_lr"])
        alternating=from_hits([0,1,0,1,0,1])
        self.assertTrue(alternating["independence_estimable"])
        self.assertTrue(math.isfinite(alternating["independence_lr"]))
        self.assertTrue(any("boundary" in warning for warning in alternating["warnings"]))

    def test_strict_breaches_signed_units_and_severity_descriptive_only(self):
        result=run({"losses":[-2,-1,1,3,4],"var_forecasts":[-2,-2,1,2,2],"confidence":.8})
        self.assertEqual(result["breaches"],[False,True,False,True,True])
        self.assertEqual(result["breach_indices"],[1,3,4])
        self.assertEqual(result["longest_breach_run"],2)
        self.assertAlmostEqual(result["mean_exceedance_over_var"],4/3)
        self.assertAlmostEqual(result["mean_loss_on_breach"],2)
        self.assertEqual(result["maximum_exceedance_over_var"],2)
        self.assertIn("do not calibrate expected shortfall",result["validation_limit"])

    def test_invalid_alignment_confidence_and_numerical_bounds(self):
        invalid=[{"losses":[1,2],"var_forecasts":[1]},
                 {"losses":[1],"var_forecasts":[1]},
                 {"losses":[1,2],"var_forecasts":[1,1],"confidence":1},
                 {"losses":[1,2],"var_forecasts":[1,1],"test_level":0},
                 {"losses":[1e200,2],"var_forecasts":[1,1]}]
        for params in invalid:
            with self.subTest(params=params),self.assertRaises(ValueError):
                run(params)


if __name__=="__main__":
    unittest.main()
