from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from quantlab import cli, native, research_schedules as schedules, research_scripts
from quantlab.jobs import Jobs
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.store import digest


NOW = 1800000000.0


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


class ResearchScheduleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="quantlab-schedules-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.local = LocalClient(self.home)
        self.service = self.local.service
        self.store = self.service.store
        self.clock = patch("quantlab.research_schedules.time.time", return_value=NOW)
        self.clock.start(); self.addCleanup(self.clock.stop)
        self.queue = Jobs(self.store)

    def create(self, **controls):
        return self.service.schedules({"action": "create", "name": "Hourly frozen research", "operation": "model",
            "payload": {"method": "pricing", "params": {"spot": 100, "strike": 100, "rate": .03, "volatility": .2, "maturity": 1}},
            "interval_seconds": 60, "start_at": iso(NOW), **controls})

    def change(self, schedule, action, **controls):
        return self.service.schedules({"action": action, "id": schedule["id"], "expected_revision": schedule["revision"], **controls})

    def test_paused_default_resume_and_exact_due_dispatch_survive_restart(self):
        created = self.create()
        self.assertEqual(created["state"], "paused")
        self.assertEqual(schedules.tick(self.store, now=NOW)["dispatched"], 0)
        active = self.change(created, "resume")
        self.assertEqual(active["revision"], 2)
        self.assertEqual(active["next_run_at"], iso(NOW+60))
        restarted = LocalClient(self.home)
        self.assertEqual(restarted.schedule(active["id"])["config_hash"], active["config_hash"])
        self.assertEqual(schedules.tick(restarted.service.store, now=NOW+59)["dispatched"], 0)
        first = schedules.tick(restarted.service.store, now=NOW+60)
        self.assertEqual(first["dispatched"], 1)
        self.assertEqual(schedules.tick(self.store, now=NOW+60)["dispatched"], 0)
        self.assertEqual(self.queue.get(first["results"][0]["job_id"])["payload"], created["config"]["payload"])

    def test_concurrent_ticks_dispatch_one_and_skip_missed_slots_without_flood(self):
        created = self.create(enabled=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: schedules.tick(self.store, now=NOW+600), range(4)))
        self.assertEqual(sum(item["dispatched"] for item in results), 1)
        rows = self.queue.list()
        self.assertEqual(len(rows), 1)
        detail = schedules.get(self.store, created["id"], now=NOW+600)
        self.assertEqual(detail["history"][0]["due_at"], iso(NOW+600))
        self.assertEqual(detail["next_run_at"], iso(NOW+660))
        blocked = schedules.tick(self.store, now=NOW+660)
        self.assertEqual(blocked["dispatched"], 0)
        self.assertEqual(blocked["results"][0]["dispatch_status"], "skipped_overlap")
        self.assertEqual(len(self.queue.list()), 1)

    def test_manual_run_is_idempotent_and_does_not_resume_paused_schedule(self):
        created = self.create()
        first = self.change(created, "run_now", request_id="explicit-one")
        again = self.change(created, "run_now", request_id="explicit-one")
        self.assertEqual(first["job_id"], again["job_id"])
        self.assertEqual(len(self.queue.list()), 1)
        self.assertEqual(self.service.schedule(created["id"])["state"], "paused")
        other = self.change(created, "run_now", request_id="explicit-two")
        self.assertEqual(other["dispatch_status"], "skipped_overlap")

    def test_edit_pause_cancel_and_stale_revision_controls(self):
        created = self.create(enabled=True)
        updated = self.change(created, "update", interval_seconds=120, name="Reviewed cadence")
        self.assertNotEqual(updated["config_hash"], created["config_hash"])
        self.assertEqual(updated["config"]["payload"], created["config"]["payload"])
        with self.assertRaisesRegex(ValueError, "revision changed"):
            self.change(created, "pause")
        paused = self.change(updated, "pause")
        self.assertIsNone(paused["next_run_at"])
        self.assertEqual(schedules.tick(self.store, now=NOW+1000)["dispatched"], 0)
        cancelled = self.change(paused, "cancel")
        self.assertEqual(cancelled["state"], "cancelled")
        with self.assertRaisesRegex(ValueError, "cancelled"):
            self.change(cancelled, "resume")
        with self.assertRaises(ValueError): self.change(cancelled, "run_now")

    def test_timezone_and_end_exclusive_do_not_schedule_after_expiry(self):
        created = self.create(enabled=True, start_at="2027-01-15T03:00:00-05:00", end_at=iso(NOW+60))
        self.assertEqual(created["start_at"], iso(NOW))
        self.assertEqual(schedules.tick(self.store, now=NOW+60)["dispatched"], 0)
        self.assertEqual(schedules.get(self.store, created["id"], now=NOW+60)["state"], "ended")
        self.assertEqual(schedules.tick(self.store, now=NOW+1000)["checked"], 0)

    def test_invalid_intervals_clocks_credentials_and_conflicting_sources_make_no_job(self):
        for changes in ({"interval_seconds": True}, {"interval_seconds": 59}, {"interval_seconds": 31536001}, {"start_at": "2027-01-01"},
                        {"end_at": iso(NOW-1)}, {"max_attempts": 4}, {"enabled": "yes"}, {"operation": "paper"},
                        {"payload": {"method": "pricing", "params": {"api_key": "never-retain-this"}}},
                        {"source": {"kind": "script", "id": "a"*32}}):
            with self.subTest(changes=changes), self.assertRaises((ValueError, KeyError)):
                self.create(**changes)
        self.assertEqual(self.queue.list(), [])

    def test_dataset_and_project_revisions_are_frozen_and_damaged_inputs_block_safely(self):
        dataset = self.store.save_dataset({"source_id": "fixture", "raw": {"v": 1}, "records": [{"event_time": iso(NOW), "available_at": None, "value": 1}]})
        project = self.local.create_project(name="Frozen project", artifacts=[{"kind": "dataset", "id": dataset["id"]}])
        created = self.create(enabled=True, operation="prepare", payload={"dataset_id": dataset["id"], "operations": [{"op": "select", "fields": ["value"]}]},
                              project_id=project["project_id"], project_revision=project["revision"])
        self.local.revise_project(project["project_id"], project["revision"], notes="A later project revision")
        self.assertEqual(created["config"]["project_revision"], 1)
        raw = self.home/"blobs"/(dataset["raw_hash"]+".json")
        raw.write_text("{}", encoding="utf-8")
        result = schedules.tick(self.store, now=NOW)
        self.assertEqual(result["results"][0]["dispatch_status"], "blocked_inputs")
        self.assertEqual(self.queue.list(), [])
        detail = self.service.schedule(created["id"])
        self.assertNotIn(str(self.home), detail["last_error"])
        self.assertNotIn(dataset["raw_hash"], detail["last_error"])

    def test_saved_script_source_is_exact_and_configuration_chain_tampering_rejects(self):
        draft = research_scripts.save(self.store, {"code": "print('scheduled fixture')\n", "inputs": {"value": 1}})
        created = self.service.schedules({"action": "create", "source": {"kind": "script", "id": draft["id"]}, "interval_seconds": 60, "start_at": iso(NOW)})
        self.assertEqual(created["operation"], "script")
        self.assertEqual(created["config"]["payload"]["code"], "print('scheduled fixture')\n")
        self.assertEqual(created["config"]["source"]["receipt_hash"], draft["receipt_hash"])
        with self.store.connect() as db:
            receipt = json.loads(db.execute("SELECT receipt FROM research_schedule_revisions WHERE schedule_id=?", (created["id"],)).fetchone()[0])
            receipt["config"]["payload"]["code"] = "changed"
            db.execute("UPDATE research_schedule_revisions SET receipt=? WHERE schedule_id=?", (json.dumps(receipt), created["id"]))
        with self.assertRaisesRegex(RuntimeError, "integrity"):
            self.service.schedule(created["id"])

    def test_history_bound_never_forgets_an_outstanding_job(self):
        created = self.create(enabled=True)
        first = schedules.tick(self.store, now=NOW)["results"][0]["job_id"]
        with patch.object(schedules, "MAX_HISTORY", 3):
            for index in range(1, 8): schedules.tick(self.store, now=NOW+index*60)
        detail = schedules.get(self.store, created["id"], now=NOW+7*60)
        self.assertEqual(len(self.queue.list()), 1)
        self.assertEqual(detail["last_job"]["id"], first)
        self.assertLessEqual(detail["history_total"], 4)

    @unittest.skipUnless(native.available(), "Build existing C++ engine")
    def test_existing_worker_executes_recurrence_and_oneshot_without_new_service(self):
        created = self.create(enabled=True)
        first = self.queue.run_next(self.service)
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(self.service.schedule(created["id"])["last_job"]["state"], "succeeded")
        self.assertIsNone(self.queue.run_next(self.service))
        with patch("quantlab.research_schedules.time.time", return_value=NOW+60):
            second = Jobs(self.store).run_next(self.service)
        self.assertEqual(second["state"], "succeeded")
        self.assertNotEqual(first["id"], second["id"])
        self.assertTrue(self.service.reproduce(second["result"]["id"])["matches"])
        self.queue.enqueue({"action": "run", "payload": {"method": "pricing", "params": {}}})
        self.assertEqual(self.queue.run_next(self.service)["state"], "succeeded")

    @unittest.skipUnless(native.available(), "Build existing C++ engine")
    def test_failed_native_job_is_visible_and_a_later_interval_can_retry(self):
        created = self.create(enabled=True, payload={"method": "pricing", "params": {"spot": -1}})
        failed = self.queue.run_next(self.service)
        self.assertEqual(failed["state"], "failed")
        detail = self.service.schedule(created["id"])
        self.assertEqual(detail["last_job"]["state"], "failed")
        self.assertIn("inspect", detail["last_job"]["error"])
        with patch("quantlab.research_schedules.time.time", return_value=NOW+60):
            next_job = self.queue.run_next(self.service)
        self.assertEqual(next_job["state"], "failed")
        self.assertNotEqual(next_job["id"], failed["id"])

    @unittest.skipUnless(native.available(), "Build existing C++ engine")
    def test_worker_lease_recovery_retries_same_occurrence_without_overlapping_schedule(self):
        created = self.create(enabled=True, max_attempts=2)
        first = schedules.tick(self.store, now=NOW)["results"][0]["job_id"]
        claimed = self.queue.claim("expired-schedule-worker")
        self.assertEqual(claimed["id"], first)
        with patch("quantlab.research_schedules.time.time", return_value=NOW+60):
            self.assertEqual(schedules.tick(self.store)["dispatched"], 0)
            recovered = self.queue.run_next(self.service)
        self.assertEqual(recovered["id"], first)
        self.assertEqual(recovered["attempts"], 2)
        self.assertEqual(recovered["state"], "succeeded")
        self.assertEqual(len(self.queue.list()), 1)
        self.assertEqual(recovered["attempt_history"][0]["state"], "outcome_unknown")
        self.assertEqual(self.service.schedule(created["id"])["last_job"]["state"], "succeeded")

    @unittest.skipUnless(native.available(), "Build existing C++ engine")
    def test_saved_pipeline_can_explicitly_fetch_fresh_snapshots_each_interval(self):
        from quantlab import research_workflows
        fetched = []
        def fetch(body):
            rows = [{"feature": float(i), "target": 2.0*i+1, "event_time": iso(NOW-600+i*10),
                     "available_at": iso(NOW-600+i*10), "label_end": iso(NOW-599+i*10)} for i in range(8)]
            saved = self.store.save_dataset({"source_id": "scheduled_fixture", "raw": {"request": body, "sequence": len(fetched)}, "records": rows})
            fetched.append(saved["id"])
            return saved
        spec = {"name": "Explicit recurring fetch then fit", "steps": [
            {"id": "source", "operation": "fetch", "source_id": "scheduled_fixture", "params": {"limit": 8}},
            {"id": "fit", "operation": "model", "method": "factor", "params": {}, "research_selection": {
                "dataset_id": {"$ref": "source.id"}, "feature_fields": ["feature"], "target_field": "target", "label_end_field": "label_end", "as_of": iso(NOW)}}]}
        with patch.object(self.service, "fetch", side_effect=fetch):
            original = research_workflows.run(self.service, spec)
            created = self.service.schedules({"action": "create", "source": {"kind": "workflow", "id": original["id"]}, "interval_seconds": 60, "start_at": iso(NOW), "enabled": True})
            first = self.queue.run_next(self.service)
            with patch("quantlab.research_schedules.time.time", return_value=NOW+60):
                second = self.queue.run_next(self.service)
        self.assertEqual(len(set(fetched)), 3)
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(second["state"], "succeeded")
        for job in (first, second):
            self.assertEqual(job["result"]["specification_hash"], original["specification_hash"])
            self.assertEqual(job["result"]["status"], "completed")
            self.assertNotEqual(job["result"]["id"], original["id"])
        self.assertEqual(self.service.schedule(created["id"])["config"]["source"]["receipt_hash"], original["receipt_hash"])

    def test_http_and_cli_controls_use_authenticated_shared_state(self):
        server, _ = make_server(0, self.home)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True); thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(3)))
        base = "http://127.0.0.1:"+str(server.server_port)
        remote = APIClient(base, api_token(self.store))
        created = remote.save_schedule(name="HTTP schedule", operation="model", payload={"method": "pricing", "params": {}}, interval_seconds=60, start_at=iso(NOW))
        self.assertEqual(remote.schedule(created["id"])["state"], "paused")
        self.assertEqual(remote.schedules()["schedules"][0]["id"], created["id"])
        active = remote.schedule_action("resume", created["id"], created["revision"])
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cli.main(["--home", str(self.home), "research-schedule-action", "pause", active["id"], "--expected-revision", str(active["revision"])])
        self.assertEqual(result, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["state"], "paused")
        request = urllib.request.Request(base+"/api/research/schedules", data=b'{"action":"create"}', headers={"Content-Type": "application/json", "Origin": "https://foreign.example"})
        with self.assertRaises(urllib.error.HTTPError) as caught: urllib.request.urlopen(request)
        self.assertEqual(caught.exception.code, 403); caught.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as caught: urllib.request.urlopen(base+"/api/research/schedules")
        self.assertEqual(caught.exception.code, 401); caught.exception.close()


if __name__ == "__main__":
    unittest.main()
