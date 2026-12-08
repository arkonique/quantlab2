"""Failure cases and independent arithmetic for the offline source validator."""
from copy import deepcopy
from datetime import date, timedelta
import json
import math
import tempfile
import unittest

from quantlab import curve_market_data, native
from quantlab.service import Service
from scripts import validate_curve_market as ref


def atlantis_reference_fixture():
    """Independent synthetic export and retained nodes; no provider observations."""
    received = "2026-12-07T06:00:00Z"
    sha = "b"*64
    grid = [("3M", .25), ("6M", .5)] + [(str(year)+"Y", float(year)) for year in range(1, 31)]
    points = [{"tenor": tenor, "years": years, "value": math.exp(-.021*years)} for tenor, years in grid]
    body = {"benchmark_limitation": None, "convention": "ACT/365F discount factor", "currency": "CAD", "curve": "CAD-CORRA",
            "curve_source": {"object": "research/swap_trade_curves/v1/days/2026-12-04/"+sha+".json.gz", "sha256": sha},
            "date": "2026-12-04", "max_years": 30.1, "min_years": .1, "method": "Synthetic reference model",
            "points": points, "publication": None, "source": "Atlantis Data Solutions", "status": "available",
            "terms": "Synthetic fixture terms", "type": "discount", "unit": "discount_factor",
            "url": "https://atlantisdatasolutions.com/swap-curves", "version": "ois-discount-v2-cad-dated"}
    records = [{"record_type": "curve_node", "source_id": "atlantis_cad_ois", "source_reference": "https://atlantisdatasolutions.com/v1/swap-curves",
                "currency": "CAD", "index": "CAD-CORRA", "curve_id": "ATLANTIS.CAD.CORRA", "curve_role": "discount",
                "curve_date": "2026-12-04", "node_date": None, "source_tenor": point["tenor"],
                "node_time_years": point["years"], "discount_factor": point["value"], "native_time_basis": "ACT/365F",
                "quality_scope": "vendor_derived_discount_curve", "source_publication_time": None,
                "zero_rate": None, "rate_compounding": None, "available_at": received, "retrieved_at": received}
               for point in points]
    return body, records


class PublishedCurveReferenceTests(unittest.TestCase):
    def row(self):
        # Explicit synthetic reference data, not purported market observations.
        return {"record_type": "curve_node", "curve_id": "CHF.SARON.1D", "curve_date": "2026-01-02",
                "currency": "CHF", "index": "CHF-SARON", "curve_role": "discount", "node_date": "2027-01-02",
                "node_time_years": 1., "discount_factor": 1.002, "native_time_basis": "ACT/365F",
                "available_at": "2026-01-03T12:00:00Z"}

    def test_currency_role_family_and_calendar_maturity_are_not_numerical_aliases(self):
        row = self.row()
        result = ref.reference_curve([row], "CHF", "CHF-SARON", "2026-01-02", row["curve_id"])
        self.assertEqual(result["discount_factors"], [1.002])
        for field, value in (("currency", "EUR"), ("index", "CHF-LIBOR"), ("curve_role", "projection"),
                             ("source_curve_family", "government_bond_zero"), ("node_date", "2027-01-03")):
            changed = dict(row, **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                ref.reference_curve([changed], "CHF", "CHF-SARON", "2026-01-02", row["curve_id"])

    def test_negative_rates_and_geometric_interpolation(self):
        # A negative rate is allowed; logarithmic interpolation uses geometric
        # rather than arithmetic means and cannot invent an extrapolated tail.
        self.assertAlmostEqual(ref.reference_discount([1., 2.], [1.002, 1.006], 1.5), math.sqrt(1.002*1.006), places=15)
        self.assertAlmostEqual(ref.reference_discount([1.], [1.002], .5), math.sqrt(1.002), places=15)
        with self.assertRaises(ValueError):
            ref.reference_discount([1.], [1.002], 1.01)

    def test_raw_eurex_pair_detects_day_basis_units_and_maturity_errors(self):
        header = "Value DateTime,Curve ID,Maturity Offset,Maturity Date,Value Type,Value,Fact DateTime\n"
        prefix = "2026-01-02 23:59:00,CHF.SARON.1D,360,2026-12-28 00:00:00,"
        postfix = ",2026-01-02 23:59:00\n"
        raw = header+prefix+"S,0.98019867330676"+postfix+prefix+"Z,0.02000000000000"+postfix
        result = ref.eurex_raw_reference(raw)
        self.assertEqual(result[0]["source_zero_day_basis"], 360)
        self.assertEqual(result[0]["pair_count"], 1)
        for changed in (raw.replace("0.02000000000000", "2.00000000000000"),
                        raw.replace("2026-12-28", "2026-12-29"), raw.replace("360,", "365,")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                ref.eurex_raw_reference(changed)

    def test_raw_saron_preserves_six_decimal_percent_instead_of_display_rounding(self):
        raw = '"CubeId";"zirepo"\n"PublishingDate";"2026-11-23 09:00"\n\n"Date";"D0";"Value"\n"2026-11-10";"H0";"-0.038942"\n'
        records = [{"record_type": "fixing", "fixing_date": "2026-11-10", "currency": "CHF", "index": "CHF-SARON",
                    "benchmark_isin": "CH0049613687", "value": -.00038942}]
        self.assertEqual(ref.saron_raw_reference(raw, records)["max_decimal_conversion_error"], 0)
        changed = deepcopy(records)
        changed[0]["value"] = -.0004
        with self.assertRaises(ValueError):
            ref.saron_raw_reference(raw, changed)

    def test_euribor_source_zero_is_periodic_and_remains_a_projection_curve(self):
        header = "Value DateTime,Curve ID,Maturity Offset,Maturity Date,Value Type,Value,Fact DateTime\n"
        prefix = "2026-01-02 23:59:00,EUR.EURIBOR.1Y,360,2026-12-28 00:00:00,"
        postfix = ",2026-01-02 23:59:00\n"
        raw = header+prefix+"S,0.98039215686275"+postfix+prefix+"Z,0.02000000000000"+postfix
        result = ref.eurex_raw_reference(raw)[0]
        self.assertEqual(result["source_zero_compounding"], "periodic")
        self.assertEqual(result["source_zero_frequency"], 1)
        self.assertEqual(result["curve_role"], "projection_pseudo_discount")
        with self.assertRaises(ValueError):
            ref.eurex_raw_reference(raw.replace("0.98039215686275", "0.98019867330676"))

    def test_saron_largest_history_is_not_replaced_by_the_latest_filtered_receipt(self):
        metadata = [{"id": "full", "source_id": "snb_saron", "count": 6903, "fetched_at": "2026-12-06T23:10:00Z"},
                    {"id": "filtered", "source_id": "snb_saron", "count": 12, "fetched_at": "2026-12-06T23:11:00Z"},
                    {"id": "other", "source_id": "another_source", "count": 99999, "fetched_at": "2026-12-06T23:12:00Z"}]
        largest, latest = ref.saron_receipt_selection(metadata)
        self.assertEqual(largest["id"], "full")
        self.assertEqual(latest["id"], "filtered")

    def test_verified_projection_grid_cannot_be_relabelled_as_discount_source(self):
        row = dict(self.row(), currency="EUR", index="EUR-EURIBOR-3M", curve_id="EUR.EURIBOR.3M", curve_role="projection")
        curve = ref.reference_curve([row], "EUR", row["index"], row["curve_date"], row["curve_id"], role="projection")
        self.assertEqual(curve["discount_factors"], [row["discount_factor"]])
        with self.assertRaises(ValueError):
            ref.reference_curve([row], "EUR", row["index"], row["curve_date"], row["curve_id"])

    def test_atlantis_original_grid_and_factors_are_independent_of_the_normalizer(self):
        body, records = atlantis_reference_fixture()
        reference = ref.atlantis_raw_reference(json.dumps(body), records)
        self.assertEqual(reference["node_count"], 32)
        self.assertEqual(reference["max_df_copy_error"], 0)
        self.assertEqual(reference["quality_scope"], "vendor_derived_discount_curve")
        self.assertFalse(reference["underlying_source_hash_verified"])
        curve = ref.reference_curve(records, "CAD", "CAD-CORRA", "2026-12-04", "ATLANTIS.CAD.CORRA")
        self.assertEqual(curve["times"], [.25, .5]+[float(year) for year in range(1, 31)])
        self.assertAlmostEqual(ref.reference_discount(curve["times"], curve["discount_factors"], 1.7), math.exp(-.021*1.7), places=15)

    def test_atlantis_raw_identity_units_coordinates_and_missing_factors_reject(self):
        mutations = [lambda b: b.update(currency="AUD"), lambda b: b.update(curve="CAD-CDOR"),
                     lambda b: b.update(unit="percent"), lambda b: b.update(convention="ACT/360 discount factor"),
                     lambda b: b.update(publication="2026-12-04T12:00:00Z"),
                     lambda b: b["points"].pop(), lambda b: b["points"].reverse(),
                     lambda b: b["points"][0].update(years=.26), lambda b: b["points"][0].update(value=float("nan")),
                     lambda b: b["points"][0].update(value=False),
                     lambda b: b["curve_source"].update(sha256="wrong")]
        for mutate in mutations:
            body, records = atlantis_reference_fixture()
            mutate(body)
            with self.subTest(body=body), self.assertRaises(ValueError):
                ref.atlantis_raw_reference(json.dumps(body), records)
        body, records = atlantis_reference_fixture()
        duplicate = json.dumps(body).replace('"currency": "CAD"', '"currency": "CAD", "currency": "CAD"')
        with self.assertRaises(ValueError):
            ref.atlantis_raw_reference(duplicate, records)

    def test_atlantis_normalized_quality_identity_grid_and_rate_tampering_reject(self):
        for field, value in (("quality_scope", "clearing_settlement_curve"), ("currency", "AUD"),
                             ("index", "CAD-CDOR"), ("curve_id", "OTHER.CAD.CORRA"), ("curve_role", "projection"),
                             ("source_id", "other"), ("native_time_basis", "ACT/360"), ("node_date", "2027-03-04"),
                             ("node_time_years", .26), ("discount_factor", .999),
                             ("source_tenor", "6M"), ("available_at", "2026-12-03T12:00:00Z")):
            body, records = atlantis_reference_fixture()
            records[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                ref.atlantis_raw_reference(json.dumps(body), records)
        body, records = atlantis_reference_fixture()
        with self.assertRaises(ValueError):
            ref.atlantis_raw_reference(json.dumps(body), records[:-1])


@unittest.skipUnless(native.available(), "Build the C++ engine")
class PublishedSourceIndependentIntegrationTests(unittest.TestCase):
    """Synthetic source fixtures; real source evidence belongs to the runner."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.service = Service(self.temporary.name)
        rows = ["Value DateTime,Curve ID,Maturity Offset,Maturity Date,Value Type,Value,Fact DateTime"]
        epoch = date(2026, 12, 4)
        for days in range(3, 1103):
            maturity = (epoch+timedelta(days=days)).isoformat()
            zero = -.001+.0001*days/365
            for kind, value in (("S", math.exp(-zero*days/360)), ("Z", zero)):
                rows.append(f"2026-12-04 23:59:00,CHF.SARON.1D,{days},{maturity} 00:00:00,{kind},{value:.15f},2026-12-04 23:59:00")
        fetched = curve_market_data.normalize_eurex("\n".join(rows)+"\n", currency="CHF",
                    fetched_at="2026-12-06T23:10:00Z", request={"url": "https://example.invalid/synthetic-saron-clearing-curve"})
        metadata = self.service.store.save_dataset(fetched, "Explicit synthetic source fixture")
        self.snapshot = self.service.store.dataset(metadata["id"])
        self.curve = ref.reference_curve(self.snapshot["records"], "CHF", "CHF-SARON", "2026-12-04", "CHF.SARON.1D")

    def test_dense_source_parent_dated_pv_and_archived_replay(self):
        result = ref.bound_source_reference(self.service, self.snapshot, self.curve, "CHF")
        self.assertTrue(result["all_reproduced"])
        self.assertTrue(result["parent_source_identity_exact"])
        self.assertTrue(result["child_source_identity_exact"])
        self.assertTrue(result["child_parent_receipt_exact"])
        self.assertTrue(all(result["rejections"].values()))
        self.assertLessEqual(result["bound_query_df_error"], 5e-14)
        self.assertLessEqual(result["bound_child_pv_error"], 3e-7)
        parent = self.service.store.experiment(result["parent_id"])
        self.assertEqual(parent["result"]["source_node_count"], 1100)
        self.assertEqual(len(parent["result"]["discount_curve"]["times"]), 1100)

    def test_changed_source_provenance_is_detected_before_replay(self):
        result = ref.bound_source_reference(self.service, self.snapshot, self.curve, "CHF")
        metadata = deepcopy(self.snapshot["dataset"])
        metadata["provenance"]["quality_scope"] = "tampered source declaration"
        with self.service.store.connect() as database:
            database.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), metadata["id"]))
        with self.assertRaises(RuntimeError):
            self.service.reproduce(result["child_id"])

    def test_all_four_bound_term_projections_match_independent_dated_cashflow_pv(self):
        from tests.test_curve_market_data import eurex_fixture
        def snapshot(identifier):
            fetched = curve_market_data.normalize_eurex(eurex_fixture(identifier, rate=.03, offsets=(3, 30, 365, 1095)),
                currency="EUR", curve_id=identifier, fetched_at="2026-12-06T23:10:00Z",
                request={"url": "https://example.invalid/synthetic-eur-curve"})
            metadata = self.service.store.save_dataset(fetched, "Explicit synthetic EUR source fixture")
            result = self.service.store.dataset(metadata["id"])
            row = result["records"][0]
            curve = ref.reference_curve(result["records"], "EUR", row["index"], row["curve_date"], identifier, role=row["curve_role"])
            return result, curve
        discount, curve = snapshot("EUR.ESTR.1D")
        projections = {}
        for tenor in ("1M", "3M", "6M", "1Y"):
            data, pseudo = snapshot("EUR.EURIBOR."+tenor)
            projections[data["records"][0]["index"]] = (data, pseudo)
        result = ref.bound_projection_reference(self.service, discount, curve, projections)
        self.assertTrue(result["parent_reproduced"])
        self.assertTrue(result["parent_source_identities_exact"])
        self.assertEqual(result["projection_count"], 4)
        self.assertEqual(len(result["children"]), 4)
        for child in result["children"]:
            with self.subTest(index=child["index"]):
                self.assertTrue(child["reproduced"])
                self.assertTrue(child["child_source_identities_exact"])
                self.assertTrue(child["child_parent_receipt_exact"])
                self.assertGreater(child["future_term_coupon_count"], 0)
                self.assertLessEqual(child["max_term_effective_rate_error"], 5e-14)
                self.assertLessEqual(child["max_leg_pv_error"], 3e-7)
                self.assertLessEqual(child["pv_error"], 3e-7)


@unittest.skipUnless(native.available(), "Build the C++ engine")
class AtlantisSourceIndependentIntegrationTests(unittest.TestCase):
    def setUp(self):
        from quantlab import atlantis_curve_data
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.service = Service(self.temporary.name)
        body, _ = atlantis_reference_fixture()
        fetched = atlantis_curve_data.normalize(json.dumps(body), fetched_at="2026-12-07T06:00:00Z",
            request={"url": "https://atlantisdatasolutions.com/v1/swap-curves", "method": "GET", "body": None,
                     "params": {"view": "rates", "currency": "CAD", "type": "discount"}})
        metadata = self.service.store.save_dataset(fetched, "Explicit synthetic Atlantis source fixture")
        self.snapshot = self.service.store.dataset(metadata["id"])

    def test_atlantis_full_source_validation_counts_cad_and_replays_archived_parent_child(self):
        result = ref.validate(self.temporary.name)
        self.assertEqual(result["available_curve_validation_status"], "passed")
        self.assertEqual(result["failed_check_count"], 0)
        self.assertEqual(result["currency_count"], 1)
        self.assertNotIn("CAD", result["missing_currencies"])
        self.assertEqual(result["curves"][0]["quality_scope"], "vendor_derived_discount_curve")
        self.assertEqual(result["curves"][0]["node_count"], 32)
        self.assertEqual(len(result["experiments"]), 1)
        experiment = result["experiments"][0]
        self.assertTrue(experiment["all_reproduced"])
        self.assertTrue(all(experiment["rejections"].values()))
        self.assertLessEqual(experiment["bound_child_pv_error"], 3e-7)
        self.assertEqual(result["raw_references"][0]["max_df_copy_error"], 0.)

    def test_wrong_atlantis_source_quality_is_not_counted_as_verified_cad(self):
        metadata = deepcopy(self.snapshot["dataset"])
        metadata["provenance"]["quality_scope"] = "executable_market_quotes"
        with self.service.store.connect() as database:
            database.execute("UPDATE datasets SET metadata=? WHERE id=?", (json.dumps(metadata), metadata["id"]))
        result = ref.validate(self.temporary.name)
        self.assertEqual(result["available_curve_validation_status"], "incomplete")
        self.assertEqual(result["currency_count"], 0)
        self.assertIn("CAD", result["missing_currencies"])
        self.assertEqual(result["curves"][0]["status"], "failed")
        self.assertIn("quality differs", result["curves"][0]["error"]["message"])


if __name__ == "__main__":
    unittest.main()
