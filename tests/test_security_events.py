"""Synthetic evidence fixtures exercise contracts, not official-source truth."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from quantlab import security_events as events
from quantlab.store import digest

ISSUER="qli:00000000-0000-0000-0000-000000000001"
SECURITY="qls:00000000-0000-0000-0000-000000000002"
SECOND="qls:00000000-0000-0000-0000-000000000003"
OBS="2026-12-06T12:00:00Z"
REVIEW="2026-12-06T12:05:00Z"
TRUST={"fixture":{"hosts":["official.example"],"kind":"exchange","basis":"Synthetic test authority only"}}
REFS=[{"document_id":"d1","locator":"Synthetic event paragraph"}]


def point(day):return {"value":day,"precision":"date"}


def assertion(identifier="change",kind="symbol_change",effective="2022-06-09",terms=None,**extra):
    return {"assertion_id":identifier,"event_key":identifier,"event_type":kind,"security_id":SECURITY,
            "effective":point(effective),"announced":point("2022-05-31"),
            "terms":terms or {"venue":"NASDAQ","from_symbol":"FB","to_symbol":"META"},"evidence_refs":deepcopy(REFS),**extra}


def interval(identifier="fb",symbol="FB",start="2012-05-18",end="2022-06-09",**extra):
    return assertion(identifier,"alias_interval",start,{"venue":"NASDAQ","symbol":symbol,"valid_from":point(start),"valid_to":point(end)},**extra)


def fixture(assertions=None):
    raw="Synthetic official-style source fixture; no external claim or live data."
    sha=digest(raw)
    manifest={"schema_version":1,"documents":[{"document_id":"d1","authority_id":"fixture","source_url":"https://official.example/notice",
              "raw_hash":sha,"first_observed_at":OBS,"published":point("2022-06-03")}],
              "issuers":[{"issuer_id":ISSUER,"name":"Fixture issuer","external_ids":[{"scheme":"CIK","value":"0000000001"}],"evidence_refs":deepcopy(REFS)}],
              "securities":[{"security_id":SECURITY,"issuer_id":ISSUER,"description":"Fixture Class A shares",
              "external_ids":[{"scheme":"CUSIP","value":"30303M102"}],"source_listing_ids":[{"source_id":"alpha_listings","listing_id":"a"*64}],"evidence_refs":deepcopy(REFS)}],
              "assertions":assertions if assertions is not None else [assertion()],"coverage_declarations":[]}
    return manifest,{sha:raw}


def review_all(manifest):
    reviews={}
    for section in ("issuers","securities","assertions","coverage_declarations"):
        for index,record in enumerate(manifest[section]):
            reference=section+str(index)
            record["evidence_status"]="reviewed_assertion";record["verification_ref"]=reference
            documents={doc["document_id"]:doc for doc in manifest["documents"]}
            reviews[reference]={"status":"reviewed","reviewer":"Synthetic test reviewer","reviewed_at":REVIEW,
                                "claim_hash":events.claim_hash(record),"raw_hashes":sorted({documents[ref["document_id"]]["raw_hash"] for ref in record["evidence_refs"]})}
    return reviews


def run(manifest,raw,reviewed=True,**kwargs):
    reviews=review_all(manifest) if reviewed else {}
    return events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews,**kwargs)


class SecurityEventTests(unittest.TestCase):
    def test_symbol_change_retains_dates_and_boundary_only_aliases(self):
        manifest,raw=fixture();result=run(manifest,raw)
        self.assertEqual(result["status"],"reconciled",result["quarantined"])
        event=result["events"][0]
        self.assertEqual(event["effective"],point("2022-06-09"))
        self.assertIsNone(event["available_at"])
        self.assertEqual(event["known_from"],REVIEW)
        self.assertEqual(event["first_observed_at"],OBS)
        self.assertTrue(all(alias["boundary_only"] for alias in result["aliases"]))
        self.assertIsNone(next(alias for alias in result["aliases"] if alias["symbol"]=="FB")["valid_from"])
        self.assertFalse(result["coverage"]["complete"])
        self.assertFalse(result["coverage"]["original_point_in_time"])

    def test_explicit_reviewed_alias_resolves_without_ticker_join(self):
        manifest,raw=fixture([interval()]);result=run(manifest,raw)
        rows=[{"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"META","name":"Provider name","exchange":"NASDAQ"},
              {"source_id":"alpha_listings","listing_id":"b"*64,"symbol":"FB","name":"Unrelated ETF","exchange":"NASDAQ"}]
        resolution=events.resolve_listing(rows,result,"2019-12-31")
        first,second=resolution["rows"]
        self.assertEqual(first["economic_symbol"],"FB")
        self.assertEqual(first["provider_row"],rows[0])
        self.assertEqual(first["provider_symbol"],"META")
        self.assertEqual(first["security_id"],SECURITY)
        self.assertEqual(first["alias_resolution"],"verified")
        self.assertIsNone(second["security_id"])
        self.assertEqual(second["alias_resolution"],"unresolved")
        self.assertFalse(resolution["coverage_promoted"])
        self.assertIsNone(first["trading_eligibility"]["eligible"])

    def test_symbol_change_never_backfills_interval(self):
        manifest,raw=fixture();result=run(manifest,raw)
        resolution=events.resolve_listing([{"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"META"}],result,"2019-12-31")
        self.assertEqual(resolution["rows"][0]["alias_resolution"],"unresolved")
        self.assertIsNone(resolution["rows"][0]["economic_symbol"])

    def test_extracted_data_is_not_promoted_to_reviewed_identity(self):
        manifest,raw=fixture([interval()]);result=run(manifest,raw,reviewed=False)
        self.assertEqual(result["events"][0]["evidence_status"],"extracted_validated")
        resolved=events.resolve_listing([{"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"META"}],result,"2019-12-31")
        self.assertIsNone(resolved["rows"][0]["security_id"])

    def test_mutated_claim_does_not_reuse_review(self):
        manifest,raw=fixture();reviews=review_all(manifest)
        manifest["assertions"][0]["terms"]["to_symbol"]="OTHER"
        result=events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews)
        self.assertEqual(result["events"],[])
        self.assertTrue(any("claim-bound" in item["reason"] for item in result["quarantined"]))

    def test_missing_or_changed_artifact_and_untrusted_host_fail_closed(self):
        for variant in ("hash","host","credentials"):
            manifest,raw=fixture()
            if variant=="hash":raw[next(iter(raw))]="Changed source"
            else:manifest["documents"][0]["source_url"]="https://official.example.evil/notice" if variant=="host" else "https://user:password@official.example/notice"
            result=run(manifest,raw)
            self.assertEqual(result["documents"],[])
            self.assertEqual(result["events"],[])

    def test_issuer_cik_cannot_identify_security(self):
        manifest,raw=fixture();manifest["securities"][0]["external_ids"]=[{"scheme":"CIK","value":"0000000001"}]
        result=run(manifest,raw)
        self.assertEqual(len(result["issuers"]),1)
        self.assertEqual(result["securities"],[])
        self.assertEqual(result["events"],[])

    def test_knowledge_cutoff_gates_raw_identity_and_review_dependencies(self):
        manifest,raw=fixture([interval()]);reviews=review_all(manifest)
        early=events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews,knowledge_as_of="2019-12-31T23:59:59Z")
        self.assertEqual(early["events"],[])
        before_review=events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews,knowledge_as_of="2026-12-06T12:02:00Z")
        self.assertEqual(before_review["securities"],[])
        result=events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews,knowledge_as_of=REVIEW)
        self.assertEqual(len(result["events"]),1)

    def test_supersession_chain_keeps_only_corrected_fact(self):
        old=assertion("old",event_key="change",terms={"venue":"NASDAQ","from_symbol":"FB","to_symbol":"WRONG"})
        new=assertion("new",event_key="change",supersedes=["old"])
        manifest,raw=fixture([old,new]);result=run(manifest,raw)
        self.assertEqual([event["assertion_id"] for event in result["events"]],["new"])
        self.assertEqual(result["superseded_assertion_ids"],["old"])

    def test_cyclic_and_forked_corrections_do_not_pick_first(self):
        cycle=[assertion("a",event_key="change",supersedes=["b"]),assertion("b",event_key="change",supersedes=["a"])]
        manifest,raw=fixture(cycle);result=run(manifest,raw)
        self.assertEqual(result["events"],[])
        self.assertEqual(sum("Cyclic" in item["reason"] for item in result["quarantined"]),2)
        old=assertion("old",event_key="change")
        a=assertion("a",event_key="change",supersedes=["old"])
        b=assertion("b",event_key="change",supersedes=["old"],terms={"venue":"NASDAQ","from_symbol":"FB","to_symbol":"OTHER"})
        manifest,raw=fixture([old,a,b]);result=run(manifest,raw)
        self.assertEqual(result["events"],[])
        self.assertEqual(sum("forked" in item["reason"] for item in result["quarantined"]),2)

    def test_time_ordered_symbol_return_is_not_a_correction_cycle(self):
        first=assertion("first",effective="2020-01-01",terms={"venue":"NASDAQ","from_symbol":"A","to_symbol":"B"})
        second=assertion("second",effective="2021-01-01",terms={"venue":"NASDAQ","from_symbol":"B","to_symbol":"A"})
        manifest,raw=fixture([first,second]);result=run(manifest,raw)
        self.assertEqual(len(result["events"]),2)

    def test_overlapping_aliases_quarantine_all_but_keep_unrelated_action(self):
        records=[interval(end="2023-01-01"),interval("meta","META","2022-06-09","2026-12-06"),
                 assertion("dividend","dividend","2024-01-01",{"cash_per_share":"0.50","currency":"USD"})]
        manifest,raw=fixture(records);result=run(manifest,raw)
        self.assertEqual([event["event_type"] for event in result["events"]],["dividend"])
        self.assertEqual(result["aliases"],[])

    def test_alias_end_is_explicitly_exclusive_at_documented_boundary(self):
        manifest,raw=fixture([interval(),interval("meta","META","2022-06-09","2026-12-06")]);result=run(manifest,raw)
        row={"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"META","exchange":"NASDAQ"}
        before=events.resolve_listing([row],result,"2022-06-08")["rows"][0]
        after=events.resolve_listing([row],result,"2022-06-09")["rows"][0]
        self.assertEqual(before["economic_symbol"],"FB")
        self.assertEqual(after["economic_symbol"],"META")

    def test_cash_terms_suspension_and_legal_removal_remain_distinct(self):
        records=[assertion("cash","cash_merger","2022-10-27",{"cash_per_share":"54.20","currency":"USD"}),
                 assertion("suspend","trading_suspension","2022-10-28",{"venue":"NYSE"}),
                 assertion("remove","delisting","2022-11-08",{"venue":"NYSE"})]
        manifest,raw=fixture(records);result=run(manifest,raw)
        self.assertEqual(len(result["events"]),3)
        self.assertTrue(all(event["realized_cashflow"] is None and event["terminal_value"] is None and not event["payment_confirmed"] for event in result["events"]))
        row={"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"TWTR","exchange":"NYSE"}
        resolved=events.resolve_listing([row],result,"2022-11-08")["rows"][0]
        self.assertFalse(resolved["trading_eligibility"]["eligible"])
        self.assertEqual(len(resolved["trading_eligibility"]["signals"]),3)

    def test_date_only_suspension_is_intraday_unknown_and_venue_scoped(self):
        manifest,raw=fixture([assertion("suspend","trading_suspension","2022-10-28",{"venue":"NYSE"})]);result=run(manifest,raw)
        row={"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"ABC","exchange":"NYSE"}
        first=events.resolve_listing([row],result,"2022-10-28")["rows"][0]
        self.assertIsNone(first["trading_eligibility"]["eligible"])
        self.assertEqual(first["trading_eligibility"]["status"],"effective_day_intraday_unknown")
        other=events.resolve_listing([dict(row,exchange="NASDAQ")],result,"2022-10-29")["rows"][0]
        self.assertIsNone(other["trading_eligibility"]["eligible"])

    def test_split_dividend_terms_and_invalid_ratio(self):
        records=[assertion("split","split","2022-01-01",{"new_shares":2,"old_shares":1}),
                 assertion("dividend","dividend","2022-02-01",{"cash_per_share":"0.25","currency":"USD","payment_at":point("2022-03-01")}),
                 assertion("invalid","split","2022-04-01",{"new_shares":2,"old_shares":0})]
        manifest,raw=fixture(records);result=run(manifest,raw)
        self.assertEqual(len(result["events"]),2)
        self.assertEqual(len([item for item in result["quarantined"] if item["kind"]=="assertion"]),1)

    def test_shared_listing_or_security_identifier_does_not_merge_entities(self):
        manifest,raw=fixture();second=deepcopy(manifest["securities"][0]);second["security_id"]=SECOND
        manifest["securities"].append(second)
        result=run(manifest,raw)
        self.assertEqual(result["securities"],[])
        self.assertEqual(result["events"],[])

    def test_complete_declaration_is_only_a_reviewed_finite_claim(self):
        manifest,raw=fixture()
        manifest["coverage_declarations"]=[{"declaration_id":"scope","security_id":SECURITY,"start":"2022-01-01","end":"2022-12-31",
            "event_types":["symbol_change"],"completeness":"complete","statement":"Synthetic reviewer claims finite symbol-change coverage","evidence_refs":deepcopy(REFS)}]
        result=run(manifest,raw)
        self.assertEqual(result["coverage_declarations"][0]["completeness"],"complete")
        self.assertFalse(result["coverage_declarations"][0]["certified_by_reconciler"])
        self.assertFalse(result["coverage"]["complete"])

    def test_loaded_source_hash_determinism_and_resolution_integrity(self):
        manifest,raw=fixture([interval()]);reviews=review_all(manifest)
        with patch.object(events.Path,"read_bytes",side_effect=AssertionError("Unexpected disk source hash lookup")):
            first=events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews)
            second=events.reconcile_manifest(manifest,raw,trusted_authorities=TRUST,verification_registry=reviews)
        self.assertEqual(first["reconciliation_hash"],second["reconciliation_hash"])
        self.assertEqual(first["engine"]["source_sha256"],events._SOURCE_HASH)
        first["events"][0]["terms"]["symbol"]="TAMPERED"
        with self.assertRaisesRegex(ValueError,"integrity"):events.resolve_listing([],first,"2019-12-31")

    def test_repeated_oversized_artifact_cannot_bypass_materialization_cap(self):
        manifest,raw=fixture();second=deepcopy(manifest["documents"][0]);second["document_id"]="d2";manifest["documents"].append(second)
        with patch.object(events,"MAX_RAW_BYTES",8):result=run(manifest,raw)
        self.assertEqual(result["documents"],[])
        self.assertEqual(sum(item["kind"]=="document" for item in result["quarantined"]),2)

    def test_repeated_same_security_listing_binding_is_not_a_second_identity(self):
        manifest,raw=fixture([interval()]);security=manifest["securities"][0]
        security["source_listing_ids"].append(deepcopy(security["source_listing_ids"][0]))
        result=run(manifest,raw)
        self.assertEqual(result["securities"][0]["source_listing_duplicate_bindings_removed"],1)
        row={"source_id":"alpha_listings","listing_id":"a"*64,"symbol":"META"}
        self.assertEqual(events.resolve_listing([row],result,"2019-12-31")["rows"][0]["alias_resolution"],"verified")

    def test_reviewed_announcement_timestamp_does_not_claim_original_vintage(self):
        record=assertion();record["announced"]={"value":"2022-05-31T12:00:00-04:00","precision":"timestamp"}
        manifest,raw=fixture([record]);result=run(manifest,raw)
        event=result["events"][0]
        self.assertEqual(event["available_at"],"2022-05-31T16:00:00Z")
        self.assertFalse(event["original_vintage_verified"])
        self.assertEqual(event["first_observed_at"],OBS)
        self.assertEqual(event["known_from"],REVIEW)


if __name__=="__main__":unittest.main()
