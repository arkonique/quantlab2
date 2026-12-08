"""Security-master coverage, receipt causality and source-episode identity."""
import copy
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from quantlab.security_master import build_view, inventory
from quantlab.store import Store, digest

DAY="2019-12-31"
EARLY="2026-12-05T10:00:00Z"
LATE="2026-12-06T10:00:00Z"


def row(symbol="AAA",name="Alpha Incorporated",ipo="2010-06-01",end=None,state="active",day=DAY,receipt=EARLY,exchange="NYSE"):
    episode={"source_id":"alpha_listings","symbol":symbol,"exchange":exchange,"asset_type":"Stock","ipo_date":ipo}
    economics={**episode,"name":name,"delisting_date":end,"status":state}
    return {**economics,"listing_id":digest(episode),"fact_id":digest(economics),"security_id":None,"issuer_id":None,
            "provider_status":state.title(),"requested_date":day,"retrieved_at":receipt,"known_from":receipt,"available_at":receipt}


class SecurityMasterTests(unittest.TestCase):
    def setUp(self):
        # Store's atomic no-overwrite blobs require hard links. Keep temporary
        # stores on the workspace volume, where this filesystem feature is used.
        directory=Path(__file__).resolve().parents[1]/"build"/"test-stores"
        directory.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=directory);self.addCleanup(self.temp.cleanup)
        self.store=Store(self.temp.name)

    def save(self,rows,state="active",day=DAY,receipt=EARLY,quarantine=0,raw="fixture source CSV",provenance_extra=None,quarantined_records=None):
        params={"function":"LISTING_STATUS","state":state}
        if day is not None:params["date"]=day
        provenance={"requested_state":state,"requested_date":day,"schema_validated":True,"validated_empty_response":not rows,
                    "quarantine_count":quarantine,"snapshot_complete":not quarantine}
        provenance.update(provenance_extra or {})
        fetched={"source_id":"alpha_listings","records":copy.deepcopy(rows),"raw":raw,
                 "fetched_at":receipt,"request":{"params":params},"provenance":provenance}
        if quarantined_records is not None:fetched["quarantined_records"]=quarantined_records
        return self.store.save_dataset(fetched,allow_empty=not rows)

    def pair(self,active=None,delisted=None,day=DAY,receipt=EARLY):
        a=self.save(active if active is not None else [row(day=day,receipt=receipt)],day=day,receipt=receipt)
        d=self.save(delisted if delisted is not None else [row("OLD","Old Issuer","2000-01-01","2015-01-01","delisted",day,receipt)],state="delisted",day=day,receipt=receipt)
        return a,d

    def test_exact_pair_gives_active_membership_and_separate_delisted_ledger(self):
        a,d=self.pair()
        view=build_view(self.store,DAY)
        self.assertEqual(view["status"],"ready")
        self.assertEqual([r["symbol"] for r in view["universe"]],["AAA"])
        self.assertEqual([r["symbol"] for r in view["delisted"]],["OLD"])
        self.assertEqual({b["dataset_id"] for b in view["source_bindings"]},{a["id"],d["id"]})
        self.assertFalse(view["coverage"]["complete"])
        self.assertFalse(view["coverage"]["original_point_in_time"])
        self.assertTrue(view["coverage"]["historical_vendor_assertion"])
        self.assertTrue(all(r["security_id"] is None and r["issuer_id"] is None for r in view["universe"]+view["delisted"]))
        self.assertFalse(any("return" in r or "terminal_price" in r for r in view["delisted"]))

    def test_retrospectively_renamed_meta_is_a_provider_alias_not_original_ticker(self):
        # Actual live 2019 query evidence returned META, although the Nasdaq
        # FB-to-META trading-symbol change was effective June 9, 2022. Retain
        # the vendor assertion without rewriting it or certifying the old alias.
        self.pair(active=[row("META","Meta Platforms Inc.","2012-05-18")])
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"ready")
        self.assertEqual(result["universe"][0]["symbol"],"META")
        self.assertEqual(result["universe"][0]["provider_symbol"],"META")
        self.assertEqual(result["universe"][0]["alias_basis"],"provider_query_alias_may_be_retrospectively_renamed")
        self.assertFalse(result["coverage"]["historical_aliases_verified"])
        self.assertFalse(result["coverage"]["original_point_in_time"])
        self.assertFalse(inventory(self.store)["coverage"]["historical_aliases_verified"])
        self.assertNotIn("original_symbol",result["universe"][0])
        self.assertIsNone(result["universe"][0]["security_id"])

    def test_no_current_or_nearby_date_fallback_for_missing_history(self):
        self.save([row(day=None)],day=None)
        self.pair(day="2020-01-02")
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["universe"],[])
        self.assertEqual(result["coverage"]["blocked_reasons"].count("missing_exact_date_status_snapshot"),2)
        dates=inventory(self.store)["coverage"]["exact_dates"]
        self.assertEqual(dates,[{"effective_date":"2020-01-02","states":["active","delisted"],"paired":True}])

    def test_observed_policy_needs_explicit_receipt_cutoff_and_never_backdates(self):
        self.pair()
        absent=build_view(self.store,DAY,policy="observed")
        self.assertIn("knowledge_cutoff_required",absent["coverage"]["blocked_reasons"])
        early=build_view(self.store,DAY,policy="observed",knowledge_as_of="2020-01-01T00:00:00Z")
        self.assertEqual(early["status"],"blocked")
        self.assertIn("snapshot_after_knowledge_cutoff",early["coverage"]["blocked_reasons"])
        observed=build_view(self.store,DAY,policy="observed",knowledge_as_of=EARLY)
        self.assertEqual(observed["status"],"ready")
        self.assertFalse(observed["coverage"]["original_point_in_time"])
        self.assertEqual(observed["universe"][0]["known_from"],EARLY)

    def test_row_receipts_cannot_backdate_source(self):
        old=row(receipt="2019-12-31T12:00:00Z")
        self.pair(active=[old])
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"blocked")
        self.assertIn("row_backdates_source_receipt",result["coverage"]["blocked_reasons"])

    def test_unverified_empty_snapshot_cannot_establish_coverage(self):
        self.pair(delisted=[])
        metadata=self.store.datasets()
        next(m for m in metadata if m["request"]["params"]["state"]=="delisted")["provenance"]["schema_validated"]=False
        with patch.object(self.store,"datasets",return_value=metadata):
            result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"blocked")
        self.assertIn("missing_exact_date_status_snapshot",result["coverage"]["blocked_reasons"])

    def test_disjoint_sprint_and_sentinel_episodes_survive_with_reuse_flag(self):
        sprint=row("S","Sprint Corporation","1999-01-01","2020-04-01")
        self.pair(active=[sprint])
        newday="2022-06-08"
        sentinel=row("S","SentinelOne Inc.","2021-06-30",day=newday)
        old=row("S","Sprint Corporation","1999-01-01","2020-04-01","delisted",newday)
        self.pair(active=[sentinel],delisted=[old],day=newday)
        past=build_view(self.store,DAY,symbols=["S"])
        newer=build_view(self.store,newday,symbols=["S"])
        self.assertEqual(len(past["universe"]),1)
        self.assertEqual(len(newer["universe"]),1)
        self.assertNotEqual(past["universe"][0]["listing_id"],newer["universe"][0]["listing_id"])
        self.assertTrue(past["universe"][0]["symbol_reuse_detected"])
        self.assertFalse(newer["universe"][0]["cross_episode_join_allowed"])
        self.assertEqual(newer["quarantined"],[])

    def test_overlap_and_same_episode_active_delisted_conflicts_quarantined(self):
        active=[row("DUP","One","2001-01-01"),row("DUP","Two","2002-01-01")]
        self.pair(active=active)
        result=build_view(self.store,DAY)
        self.assertEqual(result["universe"],[])
        self.assertEqual(len(result["quarantined"]),2)
        self.assertTrue(any(e["code"]=="simultaneous_active_episode_overlap" for e in result["exceptions"]))
        self.assertEqual(result["status"],"ready")
        self.assertTrue(result["coverage"]["available_subset_only"])

    def test_same_ipo_none_and_dated_ends_sort_without_merging_venues(self):
        ongoing=row("VENUE","Venue Episode","2000-01-01",exchange="NASDAQ")
        closed=row("VENUE","Venue Episode","2000-01-01","2010-01-01","delisted",exchange="NYSE")
        self.pair(active=[ongoing],delisted=[closed])
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"ready")
        self.assertEqual(result["universe"],[])
        self.assertEqual(len(result["quarantined"]),2)
        self.assertEqual(len({r["listing_id"] for r in result["quarantined"]}),2)
        self.assertEqual({r["exchange"] for r in result["quarantined"]},{"NYSE","NASDAQ"})

    def test_prefix_maximum_quarantines_nested_cluster_preserves_disjoint_episode(self):
        day="2026-12-04"
        active=row("NEST","Newest Episode","2026-01-01",day=day)
        old=[row("NEST","Outer Episode","2000-01-01","2025-01-01","delisted",day),
             row("NEST","Nested First","2005-01-01","2006-01-01","delisted",day),
             row("NEST","Nested Later","2010-01-01","2011-01-01","delisted",day)]
        self.pair(active=[active],delisted=old,day=day)
        result=build_view(self.store,day)
        self.assertEqual([r["listing_id"] for r in result["universe"]],[active["listing_id"]])
        self.assertEqual({r["listing_id"] for r in result["quarantined"]},{r["listing_id"] for r in old})
        self.assertTrue(all("overlapping_symbol_episodes" in r["quarantine_reasons"] for r in result["quarantined"]))
        self.assertTrue(result["universe"][0]["symbol_reuse_detected"])

    def test_same_day_touching_episode_boundaries_are_quarantined(self):
        self.pair(active=[row("TOUCH","New","2010-01-01")],
                  delisted=[row("TOUCH","Old","2000-01-01","2010-01-01","delisted")])
        result=build_view(self.store,DAY)
        self.assertEqual(result["universe"],[])
        self.assertEqual(len(result["quarantined"]),2)
        self.assertTrue(all("overlapping_symbol_episodes" in r["quarantine_reasons"] for r in result["quarantined"]))

    def test_exact_duplicate_episode_cannot_double_count_membership(self):
        asset=row()
        self.pair(active=[asset,copy.deepcopy(asset)])
        result=build_view(self.store,DAY)
        self.assertEqual(result["universe"],[])
        self.assertEqual(len(result["quarantined"]),2)
        self.assertTrue(any(e["code"]=="duplicate_source_episode" for e in result["exceptions"]))

    def test_row_bounds_unknown_start_and_upstream_quarantine_are_visible(self):
        active=[row("NOIPO",ipo=None),row("FUTURE",ipo="2020-01-01"),row("ENDED",end=DAY),row("GOOD")]
        self.save(active,quarantine=7)
        self.save([],state="delisted")
        result=build_view(self.store,DAY)
        self.assertEqual([r["symbol"] for r in result["universe"]],["GOOD"])
        self.assertEqual(len(result["quarantined"]),3)
        self.assertEqual(result["coverage"]["source_quarantine_count"],7)
        self.assertTrue(any(e["code"]=="upstream_source_quarantine" for e in result["exceptions"]))
        self.assertFalse(result["coverage"]["complete"])

    def test_source_quarantine_artifact_binds_missing_start_without_fabricated_id(self):
        excluded={"original_fields":{"symbol":"GM","name":"Missing Start","exchange":"NYSE","assetType":"Stock","ipoDate":"null"},
                  "quarantine_id":"fixture-quarantine","reason":"Invalid listing IPO date"}
        asset=row()
        self.store.save_dataset({"source_id":"alpha_listings","records":[asset],"quarantined_records":[excluded],"raw":"fixture",
             "fetched_at":EARLY,"request":{"params":{"date":DAY,"state":"active"}},
             "provenance":{"schema_validated":True,"requested_date":DAY,"requested_state":"active","quarantine_count":1,"snapshot_complete":False}})
        self.save([],state="delisted")
        result=build_view(self.store,DAY,symbols=["GM"])
        self.assertEqual(result["universe"],[])
        self.assertEqual(result["quarantined"][0]["symbol"],"GM")
        self.assertIsNone(result["quarantined"][0]["listing_id"])
        self.assertTrue(any(b["quarantine_hash"] for b in result["source_bindings"]))
        self.assertFalse(any(e["code"]=="symbol_not_reported" for e in result["exceptions"]))

    def test_future_identity_evidence_does_not_change_past_observed_hash(self):
        self.pair(active=[row("S","Sprint","1999-01-01")])
        baseline=build_view(self.store,DAY,policy="observed",knowledge_as_of=EARLY)
        self.pair(active=[row("S","SentinelOne","2021-06-30",day="2022-06-08",receipt=LATE)],day="2022-06-08",receipt=LATE)
        replay=build_view(self.store,DAY,policy="observed",knowledge_as_of=EARLY)
        self.assertEqual(baseline["view_hash"],replay["view_hash"])
        self.assertEqual(len(replay["universe"]),1)
        retrospective=build_view(self.store,DAY)
        self.assertEqual(retrospective["universe"],[])
        self.assertTrue(any(e["code"]=="overlapping_symbol_episodes" for e in retrospective["exceptions"]))

    def test_same_episode_name_changes_are_flagged_without_erasing_membership(self):
        self.pair(active=[row("AAA","Earlier Issuer Name")])
        self.pair(active=[row("AAA","Later Issuer Name",day="2020-01-02")],day="2020-01-02")
        result=build_view(self.store,DAY)
        self.assertEqual(result["universe"][0]["name"],"Earlier Issuer Name")
        self.assertTrue(result["universe"][0]["reported_name_history"])
        self.assertEqual(result["quarantined"],[])

    def test_latest_revision_by_receipt_and_ambiguous_same_receipt_fail_closed(self):
        self.pair()
        self.save([row(name="Changed Name",receipt=LATE)],receipt=LATE)
        early=build_view(self.store,DAY,knowledge_as_of=EARLY)
        late=build_view(self.store,DAY,knowledge_as_of=LATE)
        self.assertEqual(early["universe"][0]["name"],"Alpha Incorporated")
        self.assertEqual(late["universe"][0]["name"],"Changed Name")
        self.save([row(name="Conflicting Same Receipt",receipt=LATE)],receipt=LATE)
        conflict=build_view(self.store,DAY)
        self.assertEqual(conflict["status"],"blocked")
        self.assertIn("ambiguous_snapshot_revision",conflict["coverage"]["blocked_reasons"])

    def test_equal_accepted_rows_do_not_hide_raw_quarantine_or_provenance_conflicts(self):
        first,inactive=self.pair()
        for label,kwargs in (("raw",{"raw":"different source response"}),
                             ("provenance",{"provenance_extra":{"parser_version":2}}),
                             ("quarantine",{"quarantine":1,"quarantined_records":[{"reason":"additional missing context"}]})):
            with self.subTest(evidence=label):
                candidate=self.save([row()],**kwargs)
                relevant={first["id"],inactive["id"],candidate["id"]}
                metadata=[m for m in self.store.datasets() if m["id"] in relevant]
                with patch.object(self.store,"datasets",return_value=metadata):result=build_view(self.store,DAY)
                self.assertEqual(result["status"],"blocked")
                self.assertIn("ambiguous_snapshot_revision",result["coverage"]["blocked_reasons"])
                self.assertTrue({first["id"],candidate["id"]}<={b["dataset_id"] for b in result["source_bindings"]})

    def test_explicit_verified_reparse_supersedes_ancestor_and_binds_both(self):
        old,_=self.pair()
        changed=row(name="Corrected normalization")
        revised=self.save([changed],provenance_extra={"reparsed_from_dataset":old["id"],"parser_version":2})
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"ready")
        self.assertEqual(result["universe"][0]["name"],"Corrected normalization")
        bindings={b["dataset_id"]:b for b in result["source_bindings"]}
        self.assertEqual(bindings[old["id"]]["role"],"normalization_ancestor")
        self.assertTrue(bindings[old["id"]]["data_materialized"])
        self.assertEqual(bindings[revised["id"]]["role"],"membership")
        self.assertEqual(result["normalization_lineage"][0]["ancestor_dataset_id"],old["id"])

    def test_reparse_chain_replays_from_all_frozen_binding_metadata(self):
        original,_=self.pair()
        middle=self.save([row(name="First correction")],provenance_extra={"reparsed_from_dataset":original["id"]})
        newest=self.save([row(name="Final correction")],provenance_extra={"reparsed_from_dataset":middle["id"]})
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"ready")
        self.assertEqual(result["universe"][0]["source_snapshot_id"],newest["id"])
        self.assertEqual(len(result["normalization_lineage"]),2)
        self.assertEqual(result["coverage"]["materialization"]["loaded_snapshots"],4)
        ids={binding["dataset_id"] for binding in result["source_bindings"]}
        frozen=[metadata for metadata in self.store.datasets() if metadata["id"] in ids]
        with patch.object(self.store,"datasets",return_value=frozen):replayed=build_view(self.store,DAY)
        self.assertEqual(result["view_hash"],replayed["view_hash"])

    def test_reparse_with_changed_raw_or_unrelated_fork_is_not_silently_selected(self):
        old,_=self.pair()
        self.save([row()],raw="changed raw",provenance_extra={"reparsed_from_dataset":old["id"]})
        invalid=build_view(self.store,DAY)
        self.assertIn("invalid_normalization_lineage",invalid["coverage"]["blocked_reasons"])

    def test_reparse_forks_block_and_cycles_cannot_supersede_each_other(self):
        old,_=self.pair()
        first=self.save([row(name="First revision")],provenance_extra={"reparsed_from_dataset":old["id"]})
        second=self.save([row(name="Other revision")],provenance_extra={"reparsed_from_dataset":old["id"]})
        self.assertIn("ambiguous_snapshot_revision",build_view(self.store,DAY)["coverage"]["blocked_reasons"])
        metadata=self.store.datasets()
        for item in metadata:
            if item["id"]==first["id"]:item["provenance"]["reparsed_from_dataset"]=second["id"]
            if item["id"]==second["id"]:item["provenance"]["reparsed_from_dataset"]=first["id"]
        with patch.object(self.store,"datasets",return_value=metadata):result=build_view(self.store,DAY)
        self.assertIn("normalization_lineage_cycle",result["coverage"]["blocked_reasons"])

    def test_materialization_budget_includes_verified_normalization_ancestors(self):
        old,_=self.pair()
        self.save([row(name="Reparse")],provenance_extra={"reparsed_from_dataset":old["id"]})
        with patch.object(self.store,"dataset",side_effect=AssertionError("Ancestor counts must preflight")):
            result=build_view(self.store,DAY,max_snapshots=2)
        self.assertIn("materialization_snapshot_limit",result["coverage"]["blocked_reasons"])
        self.assertEqual(result["coverage"]["materialization"]["planned_snapshots"],3)

    def test_materialization_snapshot_and_row_budgets_block_before_any_dataset_load(self):
        self.pair()
        for kwargs,code in (({"max_snapshots":1},"materialization_snapshot_limit"),
                            ({"max_rows":1},"materialization_row_limit")):
            with self.subTest(kwargs=kwargs),patch.object(self.store,"dataset",side_effect=AssertionError("No source arrays should load")):
                result=build_view(self.store,DAY,**kwargs)
            self.assertEqual(result["status"],"blocked")
            self.assertIn(code,result["coverage"]["blocked_reasons"])
            self.assertEqual(result["coverage"]["materialization"]["loaded_rows"],0)
            self.assertTrue(result["source_bindings"])
            self.assertTrue(all(b["data_materialized"] is False for b in result["source_bindings"]))

    def test_budget_counts_identity_evidence_and_quarantine_without_filter_truncation(self):
        self.pair()
        self.pair(day="2020-01-02")
        with patch.object(self.store,"dataset",side_effect=AssertionError("Preflight must include other dates")):
            blocked=build_view(self.store,DAY,symbols=["AAA"],max_rows=3)
        self.assertIn("materialization_row_limit",blocked["coverage"]["blocked_reasons"])
        self.assertEqual(blocked["coverage"]["materialization"]["planned_rows"],4)
        for kwargs in ({"max_rows":0},{"max_snapshots":True},{"max_rows":1000001},{"max_snapshots":129}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):build_view(self.store,DAY,**kwargs)

    def test_current_directory_rows_also_count_toward_aggregate_budget(self):
        self.pair()
        self.store.save_dataset({"source_id":"nasdaq_symbols","fetched_at":EARLY,"records":[{"symbol":"AAA"}],"raw":"directory"})
        with patch.object(self.store,"dataset",side_effect=AssertionError("Directory is part of total row budget")):
            result=build_view(self.store,DAY,max_rows=2)
        self.assertIn("materialization_row_limit",result["coverage"]["blocked_reasons"])
        self.assertEqual(result["coverage"]["materialization"]["planned_rows"],3)

    def test_quarantined_rows_count_in_preflight_before_any_artifact_is_loaded(self):
        excluded=[{"reason":"unknown economic context","original_fields":{"symbol":"BAD"+str(i)}} for i in range(7)]
        self.save([row()],quarantine=7,quarantined_records=excluded)
        self.save([],state="delisted")
        with patch.object(self.store,"dataset",side_effect=AssertionError("Quarantine size must be preflighted")):
            result=build_view(self.store,DAY,max_rows=7)
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["coverage"]["materialization"]["planned_rows"],8)
        self.assertIn("materialization_row_limit",result["coverage"]["blocked_reasons"])

    def test_quarantine_only_required_snapshot_is_retained_and_blocked_not_empty(self):
        self.save([],quarantine=1,quarantined_records=[{"reason":"unknown IPO","original_fields":{"symbol":"GM"}}],
                  provenance_extra={"validated_empty_response":False})
        self.save([],state="delisted")
        info=inventory(self.store)
        active=next(i for i in info["snapshots"] if i["requested_state"]=="active")
        self.assertTrue(active["quarantine_only"])
        self.assertIn("quarantine_only_snapshot",active["errors"])
        result=build_view(self.store,DAY)
        self.assertEqual(result["status"],"blocked")
        self.assertIn("quarantine_only_required_snapshot",result["coverage"]["blocked_reasons"])
        self.assertTrue(any(b["quarantine_hash"] for b in result["source_bindings"]))

    def test_nasdaq_directory_remains_observed_and_never_fills_historical_pair(self):
        self.pair()
        self.store.save_dataset({"source_id":"nasdaq_symbols","fetched_at":LATE,"raw":"directory fixture",
                                 "records":[{"symbol":"AAA","security_name":"TODAY NAME","source_id":"nasdaq_symbols","retrieved_at":LATE}],"request":{}})
        view=build_view(self.store,DAY)
        self.assertEqual(view["universe"][0]["name"],"Alpha Incorporated")
        self.assertFalse(view["nasdaq_observations"][0]["joined_to_universe"])
        observed=build_view(self.store,DAY,policy="observed",knowledge_as_of=EARLY)
        self.assertEqual(observed["nasdaq_observations"],[])

    def test_view_hash_is_deterministic_and_archived_source_matches(self):
        self.pair()
        first=build_view(self.store,DAY);second=build_view(self.store,DAY)
        self.assertEqual(first["view_hash"],second["view_hash"])
        payload={k:v for k,v in first.items() if k!="view_hash"}
        self.assertEqual(digest(payload),first["view_hash"])
        archive=self.store.read_blob(first["engine"]["source_blob_hash"])
        self.assertEqual(archive["sha256"],first["engine"]["source_sha256"])
        self.assertIn("def build_view",archive["text"])

    def test_corrupt_records_and_invalid_arguments_are_rejected(self):
        self.pair()
        original=self.store.dataset
        def corrupt(identifier):
            snapshot=original(identifier)
            snapshot["records"][0]["name"]="Modified outside immutable snapshot"
            return snapshot
        with patch.object(self.store,"dataset",side_effect=corrupt),self.assertRaisesRegex(RuntimeError,"hash mismatch"):
            build_view(self.store,DAY)
        for kwargs in ({"effective_date":"2019-02-30"},{"effective_date":DAY,"policy":"invent"},{"effective_date":DAY,"knowledge_as_of":"2020-01-01"},{"effective_date":DAY,"symbols":[]}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):build_view(self.store,**kwargs)


if __name__=="__main__":unittest.main()
