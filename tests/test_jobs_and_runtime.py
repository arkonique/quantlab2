import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from quantlab.jobs import Jobs
from quantlab.service import Service
from quantlab.store import Store


class JobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.jobs = Jobs(self.store)

    def test_due_claim_is_exclusive_and_scheduled_future_job_waits(self):
        now = self.jobs.enqueue({"action":"run","payload":{"method":"pricing"}})
        from datetime import datetime, timezone
        self.jobs.enqueue({"action":"run","payload":{},"run_at":datetime.fromtimestamp(time.time()+3600,timezone.utc).isoformat()})
        claimed = self.jobs.claim("worker-one")
        self.assertEqual(claimed["id"],now["id"])
        self.assertEqual(claimed["attempts"],1)
        self.assertIsNone(self.jobs.claim("worker-two"))

    def test_failure_retries_are_bounded_and_result_receipt_survives(self):
        job = self.jobs.enqueue({"action":"run","payload":{},"max_attempts":2})
        service = Mock()
        service.run.side_effect = ValueError("invalid covariance")
        result = self.jobs.run_next(service)
        self.assertEqual(result["state"],"queued")
        with self.store.connect() as db:
            db.execute("UPDATE jobs SET due=0 WHERE id=?",(job["id"],))
        result = self.jobs.run_next(service)
        self.assertEqual(result["state"],"failed")
        self.assertEqual(result["attempts"],2)
        self.assertIsNone(self.jobs.run_next(service))

    def test_numerical_failure_is_not_a_successful_job(self):
        self.jobs.enqueue({"action":"run","payload":{}})
        service = Mock()
        service.run.return_value={"id":"saved-failed-fit","result":{"fit_accepted":False}}
        result = self.jobs.run_next(service)
        self.assertEqual(result["state"],"failed")
        self.assertEqual(result["result"]["id"],"saved-failed-fit")

    def test_crash_lease_recovery_and_payload_integrity(self):
        job = self.jobs.enqueue({"action":"fetch","payload":{"source_id":"test"},"max_attempts":2})
        self.jobs.claim("dead")
        with self.store.connect() as db:
            db.execute("UPDATE jobs SET lease=0 WHERE id=?",(job["id"],))
        recovered = self.jobs.claim("new")
        self.assertEqual(recovered["attempts"],2)
        self.assertIn("expired",recovered["error"])
        with self.store.connect() as db:
            db.execute("UPDATE jobs SET payload='{}' WHERE id=?",(job["id"],))
        with self.assertRaisesRegex(RuntimeError,"integrity"):
            self.jobs.get(job["id"])

    def test_cancel_and_job_boundary(self):
        job = self.jobs.enqueue({"action":"run","payload":{}})
        self.assertEqual(self.jobs.cancel(job["id"])["state"],"cancelled")
        self.assertIsNone(self.jobs.claim("w"))
        for spec in ({"action":"trade","payload":{}},{"action":"run","payload":{},"max_attempts":4},{"action":"run","payload":{},"run_at":"2026-12-05T01:00:00"}):
            with self.assertRaises(ValueError):
                self.jobs.enqueue(spec)

    def test_script_failure_statuses_are_not_success(self):
        service=Mock()
        for status in ("timeout","output_limit","infrastructure_error","cleanup_failed"):
            self.jobs.enqueue({"action":"script","payload":{}})
            service.script.return_value={"id":"script-receipt","status":status}
            result=self.jobs.run_next(service)
            self.assertEqual(result["state"],"failed")
            self.assertFalse(result["attempt_accepted"])
            self.assertEqual(result["attempt_history"][-1]["result"]["status"],status)

    def test_nonfinite_result_retains_receipt_identity_and_does_not_strand_lease(self):
        self.jobs.enqueue({"action":"run","payload":{}})
        service=Mock();service.run.return_value={"id":"retained-calculation","result":{"value":float("nan")}}
        result=self.jobs.run_next(service)
        self.assertEqual(result["state"],"failed")
        self.assertIsNone(result["owner"])
        self.assertEqual(result["result"]["id"],"retained-calculation")
        self.assertIn("persisted",result["error"])
        self.assertEqual(result["attempt_history"][0]["state"],"failed")

    def test_retry_keeps_both_attempt_receipts(self):
        job=self.jobs.enqueue({"action":"run","payload":{},"max_attempts":2})
        service=Mock();service.run.side_effect=[{"id":"first-fit","result":{"fit_accepted":False}},
                                              {"id":"second-fit","result":{"converged":True}}]
        first=self.jobs.run_next(service)
        self.assertEqual(first["state"],"queued")
        with self.store.connect() as db:db.execute("UPDATE jobs SET due=0 WHERE id=?",(job["id"],))
        second=self.jobs.run_next(service)
        self.assertEqual(second["state"],"succeeded")
        self.assertEqual([attempt["result"]["id"] for attempt in second["attempt_history"]],["first-fit","second-fit"])
        self.assertEqual([attempt["state"] for attempt in second["attempt_history"]],["failed","succeeded"])

    def test_late_owner_cannot_complete_a_recovered_attempt(self):
        job=self.jobs.enqueue({"action":"run","payload":{},"max_attempts":2})
        def old_calculation(payload):
            with self.store.connect() as db:db.execute("UPDATE jobs SET lease=0 WHERE id=?",(job["id"],))
            recovered=self.jobs.claim("recovery-owner")
            self.assertEqual(recovered["attempts"],2)
            return {"id":"late-old-result","result":{"converged":True}}
        service=Mock();service.run.side_effect=old_calculation
        result=self.jobs.run_next(service)
        self.assertEqual(result["state"],"running")
        self.assertEqual(result["owner"],"recovery-owner")
        self.assertIsNone(result["result"])
        self.assertFalse(result["attempt_accepted"])
        self.assertEqual(result["attempt_outcome"],"lease_lost")
        previous=result["attempt_history"][0]
        self.assertEqual(previous["result"]["id"],"late-old-result")
        self.assertFalse(previous["diagnostics"]["accepted"])
        with self.store.connect() as db:
            audit=json.loads(db.execute("SELECT detail FROM audit WHERE action='job.attempt' ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual(audit["state"],"lease_lost")
        self.assertFalse(audit["accepted"])

    def test_expired_last_attempt_is_unknown_and_failed(self):
        job=self.jobs.enqueue({"action":"run","payload":{}})
        self.jobs.claim("dead-worker")
        with self.store.connect() as db:db.execute("UPDATE jobs SET lease=0 WHERE id=?",(job["id"],))
        self.assertIsNone(self.jobs.claim("next-worker"))
        result=self.jobs.get(job["id"])
        self.assertEqual(result["state"],"failed")
        self.assertEqual(result["attempt_history"][0]["state"],"outcome_unknown")

    def test_payload_tampering_is_quarantined_before_execution(self):
        job=self.jobs.enqueue({"action":"run","payload":{"method":"pricing"}})
        with self.store.connect() as db:db.execute("UPDATE jobs SET payload='{}' WHERE id=?",(job["id"],))
        service=Mock()
        with self.assertRaisesRegex(RuntimeError,"quarantined"):self.jobs.run_next(service)
        service.run.assert_not_called()
        with self.store.connect() as db:state=db.execute("SELECT state FROM jobs WHERE id=?",(job["id"],)).fetchone()[0]
        self.assertEqual(state,"failed")

    def test_result_tampering_is_detected(self):
        job=self.jobs.enqueue({"action":"run","payload":{}})
        service=Mock();service.run.return_value={"id":"real-receipt","result":{"converged":True}}
        self.jobs.run_next(service)
        with self.store.connect() as db:db.execute("UPDATE jobs SET result='{}' WHERE id=?",(job["id"],))
        with self.assertRaisesRegex(RuntimeError,"result integrity"):self.jobs.get(job["id"])

    def test_renewal_error_diagnostics_survive(self):
        self.jobs.enqueue({"action":"run","payload":{}})
        renewed=threading.Event()
        def fail_renew(*args):renewed.set();raise OSError("fixture registry issue")
        def calculation(payload):
            self.assertTrue(renewed.wait(2))
            return {"id":"completed","result":{"converged":True}}
        service=Mock();service.run.side_effect=calculation
        with patch("quantlab.jobs.HEARTBEAT_SECONDS",.005),patch.object(self.jobs,"_renew",side_effect=fail_renew):
            result=self.jobs.run_next(service)
        self.assertEqual(result["state"],"succeeded")
        self.assertEqual(result["attempt_history"][0]["diagnostics"]["lease_renewal_errors"][0]["error_type"],"OSError")


class NewServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.service = Service(self.tmp.name)

    def test_instrument_route_generates_real_day_count_and_rejects_typos(self):
        receipt = self.service.instrument({"operation":"year_fraction","params":{"start":"2024-01-01","end":"2025-01-01","convention":"ACT/ACT ISDA"}})
        self.assertEqual(receipt["result"],1)
        with self.assertRaises(ValueError):
            self.service.instrument({"operation":"schedule","params":{"starts":"2025-01-01"}})

    def test_native_highs_adapter_receipt_and_replay(self):
        from quantlab.solvers import dependency_info
        if not dependency_info()["available"]:
            self.skipTest("Optional native HiGHS not installed")
        receipt = self.service.run({"method":"cvar_optimize","params":{"scenarios":[[-.1,-.02],[.02,.03],[.01,-.01]],"confidence":.8}})
        self.assertTrue(receipt["result"]["converged"])
        self.assertEqual(receipt["engine"]["runtime_kind"],"scipy-highs")
        self.assertTrue(self.service.reproduce(receipt["id"])["matches"])
        changed = dict(dependency_info(),native_runtime_sha256="different")
        with patch("quantlab.solvers.dependency_info",return_value=changed):
            with self.assertRaisesRegex(RuntimeError,"original pinned"):
                self.service.reproduce(receipt["id"])

    def test_validation_rejects_tampered_evidence(self):
        folder = self.service.store.home/"evidence"/"sample"
        folder.mkdir(parents=True)
        (folder/"live-sources.json").write_text(json.dumps({"sources":[],"receipt_hash":"fake"}))
        with self.assertRaisesRegex(RuntimeError,"integrity"):
            self.service.validation_status()


if __name__ == "__main__":
    unittest.main()
