"""Time/revision/alignment checks that expose silent historical data leakage."""
import copy
import unittest

from quantlab.data_engineering import (
    align_prices, align_series, asof_join, asof_records, corporate_action_adjust, inspect_records,
)


def price(symbol, event, close, available=None, retrieved="2026-01-01T00:00:00Z", **fields):
    return {"symbol":symbol,"event_time":event,"close":close,"available_at":available,
            "retrieved_at":retrieved,**fields}


class DataEngineeringTests(unittest.TestCase):
    def test_inspection_reports_real_coverage_and_no_mutations(self):
        records=[price("A","2024-01-02",100),price("A","2024-01-01",101),
                 price("A","2024-01-01T00:00:00Z",102,"2024-01-03T00:00:00Z"),
                 price("B","invalid",float("nan"))]
        snapshot=copy.deepcopy(records)
        result=inspect_records(records)
        self.assertEqual(result["record_count"],4)
        self.assertEqual(result["missing_available_at"],3)
        self.assertEqual(result["invalid_event_time"],1)
        self.assertEqual(result["invalid_close"],1)
        self.assertEqual(result["duplicate_observations"],1)
        self.assertEqual(result["revision_groups"],1)
        self.assertEqual(result["out_of_order_events"],1)
        self.assertEqual(result["coverage"]["A"]["unique_events"],2)
        self.assertEqual(records[:3],snapshot[:3])

    def test_asof_uses_publication_not_latest_revision_or_receipt(self):
        records=[price("GDP","2024-01-01",1,"2024-02-01T14:00:00Z"),
                 price("GDP","2024-01-01",2,"2024-04-01T14:00:00Z"),
                 price("GDP","2024-01-02",999,None)]
        early=asof_records(records,"2024-03-01T00:00:00Z")
        self.assertEqual([r["close"] for r in early],[1])
        later=asof_records(records,"2024-05-01T00:00:00Z")
        self.assertEqual([r["close"] for r in later],[2])
        self.assertEqual(asof_records(records,"2024-05-01T00:00:00Z",knowledge_cutoff="2024-05-01T00:00:00Z"),[])
        with self.assertRaises(ValueError):
            asof_records(records,"2024-05-01")

    def test_asof_normalizes_offset_duplicates_and_rejects_ambiguous_revision(self):
        records=[price("A","2024-01-01T16:00:00Z",100,"2024-01-01T17:00:00Z"),
                 price("A","2024-01-01T11:00:00-05:00",101,"2024-01-02T12:00:00-05:00")]
        result=asof_records(records,"2024-01-03T00:00:00Z")
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["close"],101)
        self.assertEqual(result[0]["event_time"],"2024-01-01T16:00:00Z")
        ambiguous=[records[0],dict(records[0],close=999)]
        with self.assertRaisesRegex(ValueError,"Conflicting revisions"):
            asof_records(ambiguous,"2024-01-03T00:00:00Z")

    def test_asof_does_not_include_a_future_event_with_early_publication(self):
        records=[price("A","2024-02-01",999,"2024-01-01T00:00:00Z")]
        self.assertEqual(asof_records(records,"2024-01-15T00:00:00Z"),[])

    def test_macro_period_labels_preserve_semantics_and_never_supply_publication(self):
        records=[price("YEAR","2024",1,"2025-01-01T00:00:00Z"),
                 price("MONTH","2024-02",2,"2024-03-01T00:00:00Z"),
                 price("QUARTER","2024-Q2",3,"2024-07-01T00:00:00Z"),
                 price("BLS","2024-M02",4,"2024-03-01T00:00:00Z")]
        selected=asof_records(records,"2026-01-01T00:00:00Z")
        mapped={r["symbol"]:r for r in selected}
        self.assertEqual(mapped["YEAR"]["event_time"],"2024-01-01T00:00:00Z")
        self.assertEqual(mapped["YEAR"]["event_time_precision"],"year")
        self.assertEqual(mapped["MONTH"]["event_time_label"],"2024-02")
        self.assertEqual(mapped["QUARTER"]["event_time"],"2024-04-01T00:00:00Z")
        self.assertEqual(mapped["QUARTER"]["event_time_precision"],"quarter")
        aligned=align_prices([records[1],records[3]],["MONTH","BLS"])
        self.assertEqual(aligned["prices"],[[2,4]])
        self.assertTrue(any("period starts" in w for w in aligned["warnings"]))
        for bad in ("2024-M13","2024-13","2024-Q5"):
            with self.subTest(label=bad), self.assertRaises(ValueError):
                align_prices([price("X",bad,1)])
        with self.assertRaises(ValueError):
            asof_records([price("X","2024",1,"2024-02")],"2026-01-01T00:00:00Z")
        self.assertEqual(inspect_records([price("X","bad",1,"2024-01-01T00:00:00Z")])["point_in_time_eligible_count"],0)

    def test_alignment_intersects_exact_utc_events_without_forward_fill(self):
        records=[price("A","2024-01-01T16:00:00Z",100,"2024-01-01T16:01:00Z"),
                 price("A","2024-01-02T16:00:00Z",101,"2024-01-02T16:01:00Z"),
                 price("B","2024-01-01T11:00:00-05:00",50,"2024-01-01T16:00:00Z"),
                 price("B","2024-01-03T16:00:00Z",51,None)]
        result=align_prices(records,["A","B"])
        self.assertEqual(result["prices"],[[100,50]])
        self.assertEqual(result["timestamps"],["2024-01-01T16:00:00Z"])
        self.assertEqual(result["dropped_noncommon"],{"A":1,"B":1})
        # A's publication is after the last supplied common close, never index zero.
        self.assertEqual(result["available_indices"],[[None,0]])

    def test_alignment_resolves_only_explicit_cutoff_and_marks_unknown_times(self):
        records=[price("A","2024-01-01",100,"2024-01-02T00:00:00Z"),
                 price("A","2024-01-01",102,"2024-01-05T00:00:00Z"),
                 price("B","2024-01-01",50,"2024-01-02T00:00:00Z")]
        with self.assertRaisesRegex(ValueError,"Unresolved duplicate"):
            align_prices(records)
        self.assertEqual(align_prices(records,as_of="2024-01-04T00:00:00Z")["prices"],[[100,50]])
        unknown=align_prices([price("A","2024-01-01",100)])
        self.assertEqual(unknown["available_indices"],[[None]])
        self.assertTrue(any("UTC day labels" in w for w in unknown["warnings"]))

    def test_alignment_requires_explicit_absorbing_total_loss(self):
        records=[price("A","2024-01-01",100),price("A","2024-01-02",0)]
        with self.assertRaisesRegex(ValueError,"delisted=true"):
            align_prices(records)
        records[1]["delisted"]=True
        self.assertEqual(align_prices(records)["prices"],[[100],[0]])
        with self.assertRaisesRegex(ValueError,"resurrect"):
            align_prices(records+[price("A","2024-01-03",1)])

    def test_signed_macro_levels_align_without_asset_return_or_delisting_rules(self):
        records=[{"series":"RATES","event_time":"2024-M01","value":-.01,"available_at":"2024-02-01T00:00:00Z"},
                 {"series":"RATES","event_time":"2024-M02","value":0,"available_at":"2024-03-01T00:00:00Z"},
                 {"series":"SPREAD","event_time":"2024-01","value":-2,"available_at":"2024-02-02T00:00:00Z"},
                 {"series":"SPREAD","event_time":"2024-02","value":3,"available_at":"2024-03-02T00:00:00Z"}]
        aligned=align_series(records,symbols=["RATES","SPREAD"])
        self.assertEqual(aligned["values"],[[-.01,-2],[0,3]])
        self.assertEqual(aligned["timestamps"],["2024-01-01T00:00:00Z","2024-02-01T00:00:00Z"])
        self.assertNotIn("prices",aligned)
        self.assertTrue(any("not interpret" in w for w in aligned["warnings"]))
        with self.assertRaises(ValueError):
            align_series([dict(records[0],value=float("inf"))])

    def test_asof_join_does_not_backfill_revisions_or_cross_entities(self):
        observations=[price("A","2024-02-15T00:00:00Z",100),price("A","2024-04-15T00:00:00Z",110),
                      price("B","2024-04-15T00:00:00Z",50)]
        features=[{"symbol":"A","feature":"earnings","event_time":"2024-01-01","available_at":"2024-02-01T00:00:00Z","value":1},
                  {"symbol":"A","feature":"earnings","event_time":"2024-01-01","available_at":"2024-04-01T00:00:00Z","value":2},
                  {"symbol":"A","feature":"unknown","event_time":"2024-01-01","available_at":None,"value":999},
                  {"symbol":"A","feature":"future","event_time":"2025-01-01","available_at":"2024-01-01T00:00:00Z","value":999}]
        result=asof_join(observations,features)
        self.assertEqual(result[0]["features"]["earnings"]["value"],1)
        self.assertEqual(result[1]["features"]["earnings"]["value"],2)
        self.assertEqual(result[2]["features"],{})
        self.assertNotIn("unknown",result[1]["features"])
        self.assertNotIn("future",result[1]["features"])

    def test_forward_split_and_dividend_wealth_uses_explicit_convention(self):
        records=[price("A","2024-01-01",100),price("A","2024-01-02",49),price("A","2024-01-03",50)]
        actions=[{"symbol":"A","event_time":"2024-01-02","type":"split","ratio":2},
                 {"symbol":"A","event_time":"2024-01-02","type":"dividend","cash":1}]
        result=corporate_action_adjust(records,actions,price_basis="raw")
        rows=result["records"]
        self.assertAlmostEqual(rows[1]["total_return"],0)
        self.assertAlmostEqual(rows[1]["total_return_index"],100)
        self.assertAlmostEqual(rows[2]["total_return_index"],100*50/49)
        self.assertEqual(rows[1]["close"],49)
        self.assertTrue(any("unknown publication" in w for w in result["warnings"]))
        with self.assertRaisesRegex(ValueError,"adjusted"):
            corporate_action_adjust(rows,actions,price_basis="raw")

    def test_adjustment_rejects_ambiguous_rights_and_unpublished_actions(self):
        records=[price("A","2024-01-01",100,"2024-01-01T21:00:00Z"),
                 price("A","2024-01-02",50,"2024-01-02T21:00:00Z")]
        action={"symbol":"A","event_time":"2024-01-02","type":"split","ratio":2}
        with self.assertRaisesRegex(ValueError,"price_basis"):
            corporate_action_adjust(records,[action])
        with self.assertRaisesRegex(ValueError,"publication time is unknown"):
            corporate_action_adjust(records,[action],"2024-01-03T00:00:00Z",price_basis="raw")
        known=dict(action,available_at="2024-01-02T00:00:00Z")
        adjusted=corporate_action_adjust(records,[known],"2024-01-03T00:00:00Z",price_basis="raw")
        self.assertAlmostEqual(adjusted["records"][-1]["total_return_index"],100)
        with self.assertRaisesRegex(ValueError,"consolidation"):
            corporate_action_adjust(records,[known,known],price_basis="raw")

    def test_adjusted_wealth_cannot_be_available_before_a_later_action_revision(self):
        records=[price("A","2024-01-01",100,"2024-01-01T21:00:00Z"),
                 price("A","2024-01-02",50,"2024-01-02T21:00:00Z"),
                 price("A","2024-01-03",51,"2024-01-03T21:00:00Z")]
        action={"symbol":"A","event_time":"2024-01-02","type":"split","ratio":2,
                "available_at":"2024-01-04T12:00:00Z"}
        rows=corporate_action_adjust(records,[action],price_basis="raw")["records"]
        self.assertEqual(rows[1]["raw_available_at"],"2024-01-02T21:00:00Z")
        self.assertEqual(rows[1]["available_at"],"2024-01-04T12:00:00Z")
        self.assertEqual(rows[2]["total_return_index_available_at"],"2024-01-04T12:00:00Z")
        self.assertEqual(rows[2]["total_return_available_at"],"2024-01-03T21:00:00Z")


if __name__ == "__main__":
    unittest.main()
