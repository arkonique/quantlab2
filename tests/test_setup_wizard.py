"""Masked provider setup, secret-free resume and honest multi-source outcomes."""
import json,tempfile,unittest
from contextlib import contextmanager
import sqlite3
from unittest.mock import patch

from quantlab.service import Service
from quantlab import setup_wizard as wizard

ENT={"personal_use":True,"storage":True,"display":True,"redistribution":False}
KEY="SYNTHETIC-WIZARD-PRIVATE-KEY"
OTHER_KEY="SYNTHETIC-WIZARD-SECOND-KEY"
AUTH={"auth_kind":"browser_session","session_login_url":"https://example.com/login","manual_instructions":"Complete provider MFA."}


class SetupWizardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.s=Service(self.temp.name)

    def save(self,source_ids=None,connections=None,**changes):
        return self.s.setup_wizard({"action":"save","source_ids":source_ids or ["fred"],
            "connections":connections if connections is not None else [{"source_id":"fred","credentials":{"api_key":KEY}}],
            "entitlement":ENT,**changes})

    def source(self,report,name):
        return next(row for row in report["sources"] if row["id"]==name)

    def test_inventory_contains_free_key_fields_no_key_sources_and_manual_boundaries(self):
        report=self.s.setup_wizard()
        self.assertFalse(report["setup_complete"]);self.assertEqual(report["selected_source_ids"],[])
        fred=self.source(report,"fred");self.assertTrue(fred["free_tier"])
        self.assertEqual(fred["missing_fields"],["api_key"])
        self.assertEqual(fred["credential_fields"],[{"name":"api_key","label":"API key","secret":True,"required":True,"saved":False}])
        blue=self.source(report,"bluesky");self.assertEqual(blue["credential_fields"],[])
        census=self.source(report,"census");self.assertTrue(census["free_tier"])
        self.assertTrue(any(field["name"]=="api_key" and field["secret"] for field in census["credential_fields"]))
        self.assertTrue(all(row["selectable"] for row in report["sources"]))
        self.assertNotIn("broker_apis", {row["id"] for row in report["sources"]})

    def test_existing_connections_default_selected_and_only_saved_names_return(self):
        self.save()
        # Fresh state registry absent still derives selection from configured sources.
        self.s.store.set_setting(wizard.STATE_SETTING,{})
        report=self.s.setup_wizard();self.assertEqual(report["selected_source_ids"],["fred"])
        source=self.source(report,"fred");self.assertEqual(source["saved_fields"],["api_key"])
        self.assertTrue(source["credential_fields"][0]["saved"])
        self.assertEqual(source["missing_fields"],[]);self.assertNotIn(KEY,json.dumps(report))

    def test_selection_draft_resumes_without_keys_or_connection_changes(self):
        self.save()
        before=self.s.store.connections()
        r=self.s.setup_wizard({"action":"select","source_ids":["fred","alfred"]})
        self.assertFalse(r["setup_complete"]);self.assertTrue(r["in_progress"])
        self.assertEqual(self.s.store.connections(),before)
        fresh=Service(self.temp.name).setup_wizard()
        self.assertEqual(fresh["selected_source_ids"],["fred","alfred"])
        state=self.s.store.setting(wizard.STATE_SETTING);self.assertNotIn(KEY,json.dumps(state))
        with self.assertRaises(ValueError):self.s.setup_wizard({"action":"select","source_ids":["fred"],"connections":[{"credentials":{"api_key":KEY}}]})

    def test_draft_and_completion_flag_cannot_split_on_storage_failure(self):
        self.save();before=self.s.store.setting(wizard.STATE_SETTING)
        real_connect=self.s.store.connect
        class FailSecondSetting:
            def __init__(self,db):self.db=db
            def execute(self,sql,args=()):
                if sql.startswith("INSERT OR REPLACE INTO settings") and args[0]=="setup_complete":
                    raise sqlite3.OperationalError("synthetic interrupted settings commit")
                return self.db.execute(sql,args)
        @contextmanager
        def failing():
            with real_connect() as db:yield FailSecondSetting(db)
        with patch.object(self.s.store,"connect",failing),self.assertRaises(sqlite3.OperationalError):
            self.s.setup_wizard({"action":"select","source_ids":["fred","alfred"]})
        self.assertEqual(self.s.store.setting(wizard.STATE_SETTING),before)
        self.assertTrue(self.s.store.setting("setup_complete"))

    def test_all_selected_required_free_keys_validate_before_first_write(self):
        with patch.object(self.s,"save_connection",wraps=self.s.save_connection) as saved:
            with self.assertRaisesRegex(ValueError,"required setup field"):
                self.save(["fred","alfred"],[{"source_id":"fred","credentials":{"api_key":KEY}}])
            saved.assert_not_called()
        self.assertEqual(self.s.store.connections(),[])
        self.assertIsNone(self.s.store.setting(wizard.STATE_SETTING))

    def test_batch_saves_keyed_and_public_sources_with_no_provider_request(self):
        with patch("quantlab.connectors._request") as network:
            r=self.save(["fred","alfred","bluesky"],[{"source_id":"fred","credentials":{"api_key":KEY}},
                {"source_id":"alfred","credentials":{"api_key":OTHER_KEY}}])
            network.assert_not_called()
        self.assertTrue(r["setup_complete"]);self.assertFalse(r["partial_save"])
        self.assertEqual(r["saved_source_ids"],["fred","alfred","bluesky"])
        self.assertEqual(set(r["completed_source_ids"]),{"fred","alfred","bluesky"})
        self.assertNotIn(KEY,json.dumps(r));self.assertNotIn(OTHER_KEY,json.dumps(r))

    def test_reopening_keeps_saved_keys_and_can_add_browser_session_metadata(self):
        self.save()
        r=self.save(connections=[{"source_id":"fred","credentials":{"api_key":""},"session_auth":AUTH}])
        self.assertTrue(r["setup_complete"]);self.assertEqual(self.s.store.credentials("fred")["api_key"],KEY)
        self.assertEqual(self.source(r,"fred")["session_auth"],AUTH)
        self.assertNotIn(KEY,json.dumps(r))

    def test_unknown_duplicate_unselected_and_manual_sources_are_rejected(self):
        from quantlab.connectors import catalog
        manual=next(r["id"] for r in catalog() if r["status"]=="manual")
        cases=[{"source_ids":["missing"]},{"source_ids":["fred","fred"]},{"source_ids":[manual]},
            {"source_ids":["fred"],"connections":[{"source_id":"alfred","credentials":{"api_key":KEY}}]},
            {"source_ids":["fred"],"connections":[{"source_id":"fred"},{"source_id":"fred"}]}]
        for changes in cases:
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.save(**changes)
        self.assertEqual(self.s.store.connections(),[])

    def test_invalid_credential_or_session_input_does_not_change_existing_keys(self):
        self.save()
        before=self.s.store.connections()
        bad=[{"api_key":42},{"api_key":"new\nkey"},{"api_key":"x"*4097},{"other":"not-allowed"}]
        for credentials in bad:
            with self.subTest(credentials=credentials),self.assertRaises(ValueError):
                self.save(connections=[{"source_id":"fred","credentials":credentials}])
        with self.assertRaises(ValueError):self.save(connections=[{"source_id":"fred","credentials":{"api_key":OTHER_KEY},"session_auth":dict(AUTH,manual_instructions=OTHER_KEY)}])
        self.assertEqual(self.s.store.connections(),before);self.assertEqual(self.s.store.credentials("fred")["api_key"],KEY)

    def test_entitlement_is_explicit_typed_and_redistribution_stays_disabled(self):
        for entitlement in ({},{"personal_use":True},{**ENT,"storage":False},{**ENT,"display":"true"},{**ENT,"redistribution":True},{**ENT,"other":True}):
            with self.subTest(entitlement=entitlement),self.assertRaises(ValueError):self.save(entitlement=entitlement)
        self.assertEqual(self.s.store.connections(),[])

    def test_explicit_local_only_finish_creates_no_connections(self):
        r=self.s.setup_wizard({"action":"save","source_ids":[],"connections":[],"local_only":True})
        self.assertTrue(r["setup_complete"]);self.assertTrue(r["local_only"])
        self.assertEqual(r["completed_source_ids"],[]);self.assertEqual(self.s.store.connections(),[])
        with self.assertRaises(ValueError):self.s.setup_wizard({"action":"save","source_ids":[],"connections":[]})
        with self.assertRaises(ValueError):self.save(local_only=True)

    def test_unselected_existing_sources_are_never_disconnected_or_erased(self):
        self.save()
        self.save(["bluesky"],[])
        self.assertEqual({x["source_id"] for x in self.s.store.connections()},{"fred","bluesky"})
        self.assertEqual(self.s.store.credentials("fred")["api_key"],KEY)

    def test_unexpected_second_save_failure_is_honest_and_resumable(self):
        original=self.s.save_connection
        def fail_second(body):
            if body["source_id"]=="alfred":raise OSError("PRIVATE-STORAGE-ERROR-DO-NOT-PUBLISH")
            return original(body)
        with patch.object(self.s,"save_connection",side_effect=fail_second):
            r=self.save(["fred","alfred"],[{"source_id":"fred","credentials":{"api_key":KEY}},
                {"source_id":"alfred","credentials":{"api_key":OTHER_KEY}}])
        self.assertFalse(r["setup_complete"]);self.assertTrue(r["partial_save"])
        self.assertEqual(r["saved_source_ids"],["fred"]);self.assertEqual(r["failed_source_id"],"alfred")
        self.assertNotIn("PRIVATE-STORAGE-ERROR",json.dumps(r));self.assertNotIn(KEY,json.dumps(r))
        fresh=Service(self.temp.name).setup_wizard();self.assertEqual(fresh["selected_source_ids"],["fred","alfred"])
        done=self.save(["fred","alfred"],[{"source_id":"alfred","credentials":{"api_key":OTHER_KEY}}])
        self.assertTrue(done["setup_complete"]);self.assertEqual(len(self.s.store.connections()),2)

    def test_first_save_failure_does_not_claim_any_connection_completed(self):
        with patch.object(self.s,"save_connection",side_effect=RuntimeError("PRIVATE")):
            r=self.save()
        self.assertFalse(r["setup_complete"]);self.assertFalse(r["partial_save"])
        self.assertEqual(r["saved_source_ids"],[]);self.assertEqual(self.s.store.connections(),[])

    def test_unreadable_saved_vault_is_reported_without_exception_content(self):
        self.save()
        with patch.object(self.s.store,"credentials",side_effect=OSError("PRIVATE-VAULT-PATH")):
            r=self.s.setup_wizard();source=self.source(r,"fred")
            self.assertTrue(source["credentials_unavailable"]);self.assertFalse(source["credential_fields"][0]["saved"])
            self.assertNotIn("PRIVATE-VAULT-PATH",json.dumps(r))
            with self.assertRaisesRegex(ValueError,"could not be read"):self.save()
        r=self.save(connections=[{"source_id":"fred","credentials":{"api_key":OTHER_KEY},"preserve_credentials":False}])
        self.assertTrue(r["setup_complete"]);self.assertEqual(self.s.store.credentials("fred")["api_key"],OTHER_KEY)

    def test_malformed_actions_and_selections_fail_closed(self):
        cases=[None,[],{}, {"action":[]}, {"action":"save","source_ids":"fred"},
            {"action":"save","source_ids":[{}]}, {"action":"save","source_ids":[],"local_only":"true"},
            {"action":"save","source_ids":["fred"],"connections":{},"entitlement":ENT},
            {"action":"save","source_ids":["fred"],"connections":[],"entitlement":ENT,"unknown":KEY}]
        for body in cases:
            if body is None:continue # None is the public GET inventory operation.
            with self.subTest(body=body),self.assertRaises(ValueError):self.s.setup_wizard(body)


if __name__=="__main__":unittest.main()
