"""Coverage gates use synthetic finite scopes, never fictitious market proof."""
import copy
import unittest

from quantlab.coverage import certify,validate_import,component_hashes,scope_hash
from quantlab.store import digest

ARTIFACT=digest("Synthetic historical instrument master fixture; not market data")
SCOPE={"scope_id":"explicit-one-security-fixture","start":"2019-01-01","end":"2020-01-01","security_ids":["security-A"],"asset_types":["Stock"],"venues":["XNAS"]}


def fixture():
    membership={"security_id":"security-A","venue":"XNAS","start":"2019-01-01","end":"2020-01-01","evidence_refs":[ARTIFACT]}
    return {"schema_version":1,"source":{"source_id":"synthetic-user-import","basis":"user_import","artifact_hashes":[ARTIFACT]},
            "securities":[{"security_id":"security-A","asset_type":"Stock","identity_scope":"persistent_security","lifecycle_status":"ongoing","evidence_refs":[ARTIFACT]}],
            "membership":[membership],"reference_membership":[copy.deepcopy(membership)],
            "aliases":[{**membership,"symbol":"AAA"}],"events":[],"terminal_values":[]}


def policy(bundle,scope=None):
    scope=scope or SCOPE
    return {"reviewed-master":{"status":"verified","role":"master_coverage","basis":"reviewed_user_assertion", "verified_by":"Fixture reviewer; not a real data attestation",
                               "scope_hash":scope_hash(scope),"artifact_hashes":bundle["source"]["artifact_hashes"],"component_hashes":component_hashes(bundle)}}


class CoverageTests(unittest.TestCase):
    def codes(self,result):return {x["code"] for x in result["blockers"]}

    def test_default_official_documents_and_csv_shape_do_not_certify_master(self):
        bundle=fixture()
        self.assertTrue(validate_import(bundle)["accepted"])
        result=certify(SCOPE,bundle)
        self.assertFalse(result["scope_complete"])
        self.assertIn("qualified_scope_attestation_missing",self.codes(result))
        registry=policy(bundle);registry["reviewed-master"]["role"]="official_document"
        official=certify(SCOPE,bundle,verification_registry=registry)
        self.assertFalse(official["scope_complete"])

    def test_qualified_scoped_import_can_pass_without_global_or_vintage_claim(self):
        bundle=fixture();result=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertEqual(result["status"],"certified",result)
        self.assertTrue(result["scope_complete"])
        self.assertFalse(result["global_complete"])
        self.assertFalse(result["original_vintage_complete"])
        self.assertIn("qualified vendor/user assertion",result["assurance"])
        self.assertEqual(result["verification_basis"][0]["basis"],"reviewed_user_assertion")

    def test_bundle_cannot_promote_its_own_registry_or_complete_boolean(self):
        for key,value in (("verification_registry",policy(fixture())),("complete",True)):
            bundle=fixture();bundle[key]=value
            result=certify(SCOPE,bundle)
            self.assertIn("invalid_import",self.codes(result))

    def test_changed_rows_scope_or_artifacts_break_external_attestation(self):
        bundle=fixture();registry=policy(bundle)
        bundle["aliases"][0]["symbol"]="BACKPROJECTED"
        self.assertIn("qualified_scope_attestation_missing",self.codes(certify(SCOPE,bundle,verification_registry=registry)))
        scope={**SCOPE,"end":"2021-01-01"}
        self.assertFalse(certify(scope,fixture(),verification_registry=registry)["scope_complete"])
        registry=policy(fixture());registry["reviewed-master"]["artifact_hashes"]=["f"*64]
        self.assertFalse(certify(SCOPE,fixture(),verification_registry=registry)["scope_complete"])

    def test_persistent_identity_and_membership_reference_are_required(self):
        bundle=fixture();bundle["securities"][0]["identity_scope"]="listing_episode"
        result=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertIn("persistent_security_identity_unverified",self.codes(result))
        bundle=fixture();bundle["reference_membership"]=[]
        result=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertIn("reference_member_missing",self.codes(result))
        self.assertIn("membership_reference_mismatch",self.codes(result))

    def test_alias_unknown_start_and_holes_block_instead_of_inventing_history(self):
        for start in (None,"2019-06-01"):
            bundle=fixture();bundle["aliases"][0]["start"]=start
            result=certify(SCOPE,bundle,verification_registry=policy(bundle))
            self.assertIn("alias_history_gap",self.codes(result))
        bundle=fixture();bundle["aliases"][0]["boundary_only"]=True
        self.assertIn("alias_history_gap",self.codes(certify(SCOPE,bundle,verification_registry=policy(bundle))))

    def test_large_nested_alias_cluster_has_bounded_conflict_summary(self):
        bundle=fixture();scope=copy.deepcopy(SCOPE);scope["security_ids"].append("security-B")
        bundle["securities"].append({**bundle["securities"][0],"security_id":"security-B"})
        for name in ("membership","reference_membership"):bundle[name].append({**bundle[name][0],"security_id":"security-B"})
        bundle["aliases"]=[{**bundle["aliases"][0],"security_id":"security-A" if i%2 else "security-B"} for i in range(10000)]
        result=certify(scope,bundle,verification_registry=policy(bundle,scope))
        conflicts=[b for b in result["blockers"] if b["code"]=="overlapping_alias_ownership"]
        self.assertEqual(len(conflicts),1)
        self.assertEqual(conflicts[0]["record_count"],10000)
        self.assertEqual(conflicts[0]["owner_count"],2)
        self.assertFalse(result["scope_complete"])

    def test_no_event_and_no_terminal_assertions_still_need_coverage_attestation(self):
        bundle=fixture();registry=policy(bundle)
        registry["reviewed-master"]["component_hashes"].pop("actions")
        result=certify(SCOPE,bundle,verification_registry=registry)
        self.assertTrue(any(b["component"]=="actions" for b in result["blockers"]))

    def test_delisting_does_not_synthesize_zero_or_treat_entitlement_as_payment(self):
        bundle=fixture();security=bundle["securities"][0]
        security.update(lifecycle_status="terminated",termination_date="2019-10-01")
        for field in ("membership","reference_membership"):
            bundle[field][0].update(end="2019-10-01",exit_reason="termination")
        result=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertIn("terminal_outcome_missing",self.codes(result))
        bundle["terminal_values"]=[{"security_id":"security-A","effective_date":"2019-10-02","value":"54.20","currency":"USD","purpose":"terminal","kind":"cash_merger_entitlement","status":"announced","evidence_refs":[ARTIFACT]}]
        self.assertIn("unconfirmed_or_invalid_terminal_value",self.codes(certify(SCOPE,bundle,verification_registry=policy(bundle))))
        bundle["terminal_values"][0].update(kind="confirmed_cash",status="confirmed")
        confirmed=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertTrue(confirmed["scope_complete"],confirmed)

    def test_reference_termination_cannot_be_hidden_by_ongoing_identity(self):
        bundle=fixture()
        for name in ("membership","reference_membership"):bundle[name][0].update(end="2019-10-01",exit_reason="termination")
        result=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertIn("termination_reference_lifecycle_mismatch",self.codes(result))

    def test_event_payment_cannot_automatically_close_a_terminated_security(self):
        bundle=fixture();bundle["securities"][0].update(lifecycle_status="terminated",termination_date="2019-10-01")
        for name in ("membership","reference_membership"):bundle[name][0].update(end="2019-10-01",exit_reason="termination")
        bundle["terminal_values"]=[{"security_id":"security-A","effective_date":"2019-10-02","value":"1.25","currency":"USD","purpose":"event_payment","kind":"confirmed_payment","status":"confirmed","evidence_refs":[ARTIFACT]}]
        result=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertIn("terminal_outcome_missing",self.codes(result))

    def test_inconsistent_split_ratio_or_invalid_decimal_is_rejected(self):
        bundle=fixture()
        bundle["events"]=[{"event_id":"split","security_id":"security-A","event_type":"split","effective_date":"2019-02-01","terms":{"new_shares":2,"old_shares":1,"ratio":3},"evidence_refs":[ARTIFACT]}]
        self.assertIn("conflicting_split_terms",self.codes(certify(SCOPE,bundle,verification_registry=policy(bundle))))
        bundle["events"][0].update(event_type="dividend",terms={"cash_per_share":"NaN","currency":"USD"})
        self.assertIn("cash_entitlement_terms_missing",self.codes(certify(SCOPE,bundle,verification_registry=policy(bundle))))

    def test_dividend_requires_confirmed_matching_cash_outcome(self):
        bundle=fixture()
        bundle["events"]=[{"event_id":"dividend-A","security_id":"security-A","event_type":"dividend","effective":{"value":"2019-07-01","precision":"date"},
                           "verification_status":"claim_bound_review","evidence_refs":[ARTIFACT],"terms":{"cash_per_share":"1.25","currency":"USD","payment_at":{"value":"2019-07-15","precision":"date"}}}]
        missing=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertIn("confirmed_cash_payment_missing",self.codes(missing))
        bundle["terminal_values"]=[{"event_id":"dividend-A","security_id":"security-A","purpose":"event_payment","kind":"confirmed_payment","status":"confirmed","value":"1.25","currency":"USD","effective_date":"2019-07-15","evidence_refs":[ARTIFACT]}]
        good=certify(SCOPE,bundle,verification_registry=policy(bundle))
        self.assertTrue(good["scope_complete"],good)
        bundle["terminal_values"][0]["value"]="0.00"
        self.assertIn("payment_entitlement_mismatch",self.codes(certify(SCOPE,bundle,verification_registry=policy(bundle))))

    def test_original_vintage_is_separate_and_ledger_must_bind_each_record(self):
        bundle=fixture()
        required=certify(SCOPE,bundle,verification_registry=policy(bundle),require_original_vintage=True)
        self.assertTrue(required["scope_complete"])
        self.assertEqual(required["status"],"blocked")
        for name in ("securities","membership","reference_membership","aliases"):
            for row in bundle[name]:row.update(available_at="2018-12-01T12:00:00Z",publication_basis="verified_original_publication")
        # Different components can contain an identical record, so use unique
        # ledger revision IDs per unique exact record hash.
        rows={digest(row):row for name in ("securities","membership","reference_membership","aliases") for row in bundle[name]}
        bundle["vintages"]=[{"revision_id":"revision-"+str(i),"record_hash":key,"published_at":"2018-12-01T12:00:00Z","evidence_refs":[ARTIFACT]} for i,key in enumerate(rows)]
        registry=policy(bundle)
        registry["vintage"]={**registry["reviewed-master"],"role":"original_vintage_coverage"}
        result=certify(SCOPE,bundle,verification_registry=registry,require_original_vintage=True)
        self.assertTrue(result["original_vintage_complete"],result)
        self.assertEqual(result["status"],"certified")
        bundle["vintages"].pop();registry=policy(bundle);registry["vintage"]={**registry["reviewed-master"],"role":"original_vintage_coverage"}
        missing=certify(SCOPE,bundle,verification_registry=registry,require_original_vintage=True)
        self.assertFalse(missing["original_vintage_complete"])
        self.assertTrue(any(b["code"]=="original_record_version_missing" for b in missing["vintage_blockers"]))

    def test_malformed_values_and_untrusted_registry_shapes_fail_closed(self):
        for value in (float("nan"),{"invalid":"identity"}):
            bundle=fixture();bundle["securities"][0]["security_id"]=value
            self.assertFalse(certify(SCOPE,bundle)["scope_complete"])
        bundle=fixture();registry=policy(bundle);registry["reviewed-master"]["component_hashes"]=[]
        self.assertFalse(certify(SCOPE,bundle,verification_registry=registry)["scope_complete"])

    def test_deterministic_receipt_and_explicit_scope(self):
        bundle=fixture();registry=policy(bundle)
        first=certify(SCOPE,bundle,verification_registry=registry)
        self.assertEqual(first,certify(SCOPE,bundle,verification_registry=registry))
        self.assertEqual(first["receipt_hash"],digest({k:v for k,v in first.items() if k!="receipt_hash"}))
        with self.assertRaises(ValueError):certify({**SCOPE,"security_ids":[]},bundle)
        self.assertIn("source_sha256",first["engine"])

    def test_actual_event_reconciliation_contract_is_accepted_with_separate_master_review(self):
        from quantlab.security_events import reconcile_manifest,claim_hash
        security="qls:22222222-2222-4222-8222-222222222222"
        refs=[{"document_id":"official-fixture","locator":"page 1, stated terms"}]
        point=lambda value:{"value":value,"precision":"date"}
        registry_security={"security_id":security,"description":"Explicit fixture share class","evidence_refs":refs,"evidence_status":"reviewed_assertion","verification_ref":"identity-review"}
        assertions=[{"assertion_id":"alias-full","event_key":"alias-full","event_type":"alias_interval","security_id":security,"effective":point("2019-01-01"),"terms":{"venue":"XNAS","symbol":"AAA","valid_from":point("2019-01-01"),"valid_to":point("2020-01-01")},"evidence_refs":refs,"evidence_status":"reviewed_assertion","verification_ref":"alias-review"},
                    {"assertion_id":"split-two-for-one","event_key":"split","event_type":"split","security_id":security,"effective":point("2019-06-01"),"terms":{"new_shares":2,"old_shares":1},"evidence_refs":refs,"evidence_status":"reviewed_assertion","verification_ref":"split-review"},
                    {"assertion_id":"dividend-record","event_key":"dividend","event_type":"dividend","security_id":security,"effective":point("2019-07-01"),"terms":{"cash_per_share":"1.25","currency":"USD","payment_at":point("2019-07-15")},"evidence_refs":refs,"evidence_status":"reviewed_assertion","verification_ref":"dividend-review"}]
        reviews={r["verification_ref"]:{"status":"reviewed","reviewer":"Fixture reviewer","reviewed_at":"2026-12-06T12:00:00Z","claim_hash":claim_hash(r),"raw_hashes":[ARTIFACT]} for r in [registry_security]+assertions}
        manifest={"schema_version":1,"documents":[{"document_id":"official-fixture","authority_id":"fixture-exchange","source_url":"https://exchange.example/terms","raw_hash":ARTIFACT,"first_observed_at":"2026-12-06T10:00:00Z"}],"securities":[registry_security],"assertions":assertions}
        raw={ARTIFACT:"Synthetic historical instrument master fixture; not market data"}
        reconciled=reconcile_manifest(manifest,raw,trusted_authorities={"fixture-exchange":{"kind":"exchange","hosts":["exchange.example"],"basis":"offline test policy"}},verification_registry=reviews)
        self.assertEqual(reconciled["quarantined"],[],reconciled)
        bundle=fixture();scope={**SCOPE,"security_ids":[security]}
        bundle["event_reconciliation"]=reconciled
        bundle.pop("aliases");bundle.pop("events")
        bundle["securities"]=[{**reconciled["securities"][0],"identity_scope":"persistent_security","asset_type":"Stock","lifecycle_status":"ongoing"}]
        for field in ("membership","reference_membership"):bundle[field][0]["security_id"]=security
        dividend=next(e for e in reconciled["events"] if e["event_type"]=="dividend")
        bundle["terminal_values"]=[{"event_id":dividend["event_id"],"security_id":security,"purpose":"event_payment","kind":"confirmed_payment","status":"confirmed","value":"1.25","currency":"USD","effective_date":"2019-07-15","evidence_refs":refs}]
        result=certify(scope,bundle,verification_registry=policy(bundle,scope))
        self.assertTrue(result["scope_complete"],result)
        self.assertFalse(result["original_vintage_complete"])

    def test_real_reconciler_transition_boundaries_do_not_invalidate_explicit_fb_meta_intervals(self):
        from quantlab.security_events import reconcile_manifest,claim_hash
        security="qls:22222222-2222-4222-8222-222222222222"
        refs=[{"document_id":"official-fixture","locator":"synthetic alias schema fixture, not market evidence"}]
        point=lambda value:{"value":value,"precision":"date"}
        identity={"security_id":security,"description":"Provided test share class","evidence_refs":refs,"evidence_status":"reviewed_assertion","verification_ref":"identity"}
        base={"security_id":security,"evidence_refs":refs,"evidence_status":"reviewed_assertion"}
        assertions=[{**base,"assertion_id":"change","event_key":"change","event_type":"symbol_change","effective":point("2022-06-09"),"terms":{"venue":"XNAS","from_symbol":"FB","to_symbol":"META"},"verification_ref":"change"},
                    {**base,"assertion_id":"old-alias","event_key":"old-alias","event_type":"alias_interval","effective":point("2019-01-01"),"terms":{"venue":"XNAS","symbol":"FB","valid_from":point("2019-01-01"),"valid_to":point("2022-06-09")},"verification_ref":"old-alias"},
                    {**base,"assertion_id":"new-alias","event_key":"new-alias","event_type":"alias_interval","effective":point("2022-06-09"),"terms":{"venue":"XNAS","symbol":"META","valid_from":point("2022-06-09"),"valid_to":point("2023-01-01")},"verification_ref":"new-alias"}]
        reviews={r["verification_ref"]:{"status":"reviewed","reviewer":"Offline schema fixture reviewer","reviewed_at":"2026-12-06T12:00:00Z","claim_hash":claim_hash(r),"raw_hashes":[ARTIFACT]} for r in [identity]+assertions}
        manifest={"schema_version":1,"documents":[{"document_id":"official-fixture","authority_id":"fixture-exchange","source_url":"https://exchange.example/terms","raw_hash":ARTIFACT,"first_observed_at":"2026-12-06T10:00:00Z"}],"securities":[identity],"assertions":assertions}
        reconciliation=reconcile_manifest(manifest,{ARTIFACT:"Synthetic historical instrument master fixture; not market data"},trusted_authorities={"fixture-exchange":{"kind":"exchange","hosts":["exchange.example"],"basis":"offline fixture policy"}},verification_registry=reviews)
        self.assertEqual(reconciliation["quarantined"],[])
        self.assertTrue(any(a["boundary_only"] for a in reconciliation["aliases"]))
        bundle=fixture();scope={**SCOPE,"security_ids":[security],"end":"2023-01-01"}
        bundle["event_reconciliation"]=reconciliation;bundle.pop("aliases");bundle.pop("events")
        bundle["securities"]=[{**reconciliation["securities"][0],"asset_type":"Stock","identity_scope":"persistent_security","lifecycle_status":"ongoing"}]
        for name in ("membership","reference_membership"):bundle[name][0].update(security_id=security,end="2023-01-01")
        result=certify(scope,bundle,verification_registry=policy(bundle,scope))
        self.assertTrue(result["scope_complete"],result)
        self.assertNotIn("unbounded_or_invalid_alias",self.codes(result))


if __name__=="__main__":unittest.main()
