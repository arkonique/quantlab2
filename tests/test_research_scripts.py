import base64
from copy import deepcopy
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import error, request

from quantlab import research_scripts
from quantlab.cli import execute, parser
from quantlab.sdk import APIClient, LocalClient
from quantlab.server import api_token, make_server
from quantlab.service import Service
from quantlab.store import canonical, digest


def runtime_result(data=b'[{"event_time":"2026-01-01T00:00:00Z","available_at":"2026-01-02T00:00:00Z","value":2}]', media="application/json"):
    receipt = {"status": "succeeded", "stdout": "one result\n", "stderr": "", "metrics": {"count": 1}}
    receipt["receipt_hash"] = digest(receipt)
    return {"receipt": receipt,
            "artifacts": [{"name": "features.json", "data": data, "sha256": hashlib.sha256(data).hexdigest(), "media_type": media, "kind": "feature_table"}]}


class ResearchScriptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = Service(self.home)
        self.store = self.service.store
        self.dataset = self.store.save_dataset({"source_id": "test", "raw": {"original": True},
            "records": [{"value": 1, "event_time": "2026-01-01T00:00:00Z", "available_at": "2026-01-02T00:00:00Z"}]}, "Frozen observations")
        self.body = {"code": "print('result')", "dataset_ids": [self.dataset["id"]], "inputs": {"threshold": 1}}

    def run_code(self, **controls):
        with patch("quantlab.research_runtime.run_script", return_value=runtime_result(**controls)) as run:
            receipt = self.service.run_research_script(self.body)
        staged = run.call_args.kwargs["datasets"][0]
        self.assertEqual(set(staged), {"id", "records_hash", "raw_hash", "records", "raw"})
        self.assertEqual(staged["records_hash"], digest(staged["records"]))
        return receipt

    def bound_runtime_result(self, body):
        from quantlab import research_runtime
        source = research_scripts._request(body)
        _, datasets, assets = research_scripts._inputs(self.store, source, retain_data=True)
        with tempfile.TemporaryDirectory() as folder:
            manifest, hashes = research_runtime._stage(Path(folder), source['script'], source['language'], source['inputs'], datasets, assets)
        result = runtime_result()
        result['receipt'].update(schema='quantlab2.research-run.v1', language=source['language'], timeout_seconds=source['timeout_seconds'],
            policy=research_runtime.POLICY, exit_code=0, cleanup_complete=True, elapsed_seconds=0.,
            image_id='sha256:'+'1'*64, recipe=research_runtime._recipe(), runtime_sha256=hashlib.sha256(Path(research_runtime.__file__).read_bytes()).hexdigest(),
            code_sha256=hashlib.sha256(source['script'].encode()).hexdigest(), input_manifest=manifest, input_hashes=hashes,
            artifacts=[{key: value for key, value in item.items() if key != 'data'} | {'bytes':len(item['data'])} for item in result['artifacts']])
        result['receipt']['receipt_hash']=digest({key:value for key,value in result['receipt'].items() if key!='receipt_hash'})
        build=self.home/'research-runtime'/'image-receipt.json'
        build.parent.mkdir(exist_ok=True)
        build.write_bytes(canonical({'schema':'quantlab2.research-image-build.v1','image_id':result['receipt']['image_id'],
            'recipe':result['receipt']['recipe'],'packages':{},'platform':'linux/amd64','validation_scope':'controlled unit fixture, no Docker execution'}))
        return result

    def reseal_script(self, receipt):
        receipt['receipt_hash']=digest({key:value for key,value in receipt.items() if key!='receipt_hash'})
        with self.store.connect() as db:
            db.execute('UPDATE scripts SET receipt=? WHERE id=?',(json.dumps(receipt),receipt['id']))

    def test_reproduction_validates_original_artifact_bytes_before_runtime_access(self):
        receipt=self.run_code()
        item=receipt['artifacts'][0]
        forged=self.store.read_blob(item['blob_hash'])
        forged['data_base64']=base64.b64encode(b'changed').decode()
        item['blob_hash']=self.store.blob(forged)
        self.reseal_script(receipt)
        with patch('quantlab.research_runtime.status') as status, patch('quantlab.research_runtime.run_script') as run:
            with self.assertRaisesRegex(RuntimeError,'content integrity'):
                self.service.reproduce_research_script(receipt['id'])
            status.assert_not_called()
            run.assert_not_called()

    def test_runtime_evidence_is_bound_to_source_data_assets_and_output_metadata(self):
        image=b'II*\0retained-pixels'
        image_parent=self.store.save_dataset({'source_id':'image','records':[{'image_sha256':hashlib.sha256(image).hexdigest()}],
            'raw':json.dumps({'image_base64':base64.b64encode(image).decode()})})
        body={**self.body,'dataset_ids':[self.dataset['id'],image_parent['id']],'asset_selections':[{'dataset_id':image_parent['id'],'name':'scene.tif'}]}
        result=self.bound_runtime_result(body)
        with patch('quantlab.research_runtime.run_script',return_value=result):
            original=self.service.run_research_script(body)
        self.assertEqual(self.service.research_script(original['id'])['code'],body['code'])
        for mutation in ('language','image','logs','outputs','parameters','code','dataset','asset','recipe','missing_runtime','missing_outputs'):
            receipt=deepcopy(original)
            runtime=deepcopy(result['receipt'])
            if mutation=='language':receipt['language']='cpp'
            elif mutation=='image':receipt['image_id']='sha256:'+'2'*64
            elif mutation=='logs':receipt['stdout']='changed'
            elif mutation=='outputs':receipt['artifacts'][0]['name']='renamed.json'
            elif mutation=='parameters':
                source=self.store.read_blob(receipt['source_blob_hash']);source['inputs']={'threshold':2}
                receipt['source_blob_hash']=self.store.blob(source);receipt['input_sha256']=digest(source['inputs'])
            elif mutation=='missing_runtime':receipt.pop('runtime_receipt_blob_hash')
            else:
                if mutation=='code':runtime['code_sha256']='0'*64
                elif mutation=='dataset':runtime['input_manifest']['datasets'][0]['records_hash']='0'*64
                elif mutation=='asset':runtime['input_manifest']['assets'][0]['sha256']='0'*64
                elif mutation=='recipe':runtime['recipe']['files']['sql_runner.py']='0'*64
                elif mutation=='missing_outputs':runtime.pop('artifacts')
                runtime['receipt_hash']=digest({key:value for key,value in runtime.items() if key!='receipt_hash'})
                # Keep both seals and shared fields consistent, so only the
                # relationship to the frozen source can expose the substitution.
                for key,value in runtime.items():
                    if key not in {'receipt_hash','artifacts'}:receipt[key]=value
                receipt['runtime_receipt_hash']=runtime['receipt_hash']
                receipt['runtime_receipt_blob_hash']=self.store.blob(runtime)
            self.reseal_script(receipt)
            with self.subTest(mutation=mutation),self.assertRaisesRegex(RuntimeError,'integrity|missing'):
                self.service.research_script(receipt['id'])
        self.reseal_script(original)
        self.assertEqual(self.service.research_script(original['id'])['inputs'],body['inputs'])

    def test_draft_reopens_exact_code_and_inputs_without_runtime_and_cli_can_read_it(self):
        with patch("quantlab.research_runtime.run_script", side_effect=AssertionError("drafts must not execute")):
            draft = LocalClient(self.home).save_research_script(self.body["code"], dataset_ids=self.body["dataset_ids"], inputs=self.body["inputs"])
        reopened = Service(self.home).research_script(draft["id"])
        self.assertEqual(reopened["code"], self.body["code"])
        self.assertEqual(reopened["inputs"], self.body["inputs"])
        self.assertEqual(reopened["status"], "draft")
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            execute(parser().parse_args(["--home", str(self.home), "research-script", draft["id"]]))
        self.assertEqual(json.loads(captured.getvalue())["dataset_ids"], self.body["dataset_ids"])
        with self.assertRaisesRegex(ValueError, "successful"):
            self.service.publish_research_artifact({"script_id": draft["id"], "artifact_id": "a" * 32})

    def test_outputs_survive_restart_and_download_is_exact_and_tampering_is_rejected(self):
        receipt = self.run_code()
        item = receipt["artifacts"][0]
        metadata, data = Service(self.home).research_artifact(receipt["id"], item["id"])
        self.assertEqual(data, runtime_result()["artifacts"][0]["data"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), metadata["sha256"])
        forged = self.store.read_blob(item["blob_hash"])
        forged["data_base64"] = base64.b64encode(b"changed").decode()
        receipt["artifacts"][0]["blob_hash"] = self.store.blob(forged)
        receipt["receipt_hash"] = digest({key: value for key, value in receipt.items() if key != "receipt_hash"})
        with self.store.connect() as db:
            db.execute("UPDATE scripts SET receipt=? WHERE id=?", (json.dumps(receipt), receipt["id"]))
        with self.assertRaisesRegex(RuntimeError, "content integrity"):
            self.service.research_artifact(receipt["id"], item["id"])

    def test_publish_preserves_lineage_and_excludes_unverified_publication_from_history(self):
        receipt = self.run_code()
        body = {"script_id": receipt["id"], "artifact_id": receipt["artifacts"][0]["id"]}
        published = self.service.publish_research_artifact(body)
        self.assertEqual(self.store.dataset(published["id"])["records"][0]["available_at"], None)
        self.assertEqual(self.store.dataset(published["id"], "2026-02-01T00:00:00Z")["records"], [])
        lineage = published["provenance"]
        self.assertEqual(lineage["producer_receipt_hash"], receipt["receipt_hash"])
        self.assertEqual(lineage["parents"][0]["records_hash"], self.dataset["records_hash"])
        asserted = self.service.publish_research_artifact({**body, "availability_policy": "user_asserted"})
        self.assertEqual(self.store.dataset(asserted["id"])["records"][0]["available_at"], "2026-01-02T00:00:00Z")
        self.assertTrue(any("user assertions" in text for text in asserted["warnings"]))

    def test_invalid_csv_and_timezone_assertions_do_not_create_datasets(self):
        for data, media, message in [(b"x,x\n1,2", "text/csv", "headers"), (b"x,y\n1", "text/csv", "width"),
                (b'[{"available_at":"2026-01-02"}]', "application/json", "timezone")]:
            receipt = self.run_code(data=data, media=media)
            count = len(self.store.datasets())
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, message):
                self.service.publish_research_artifact({"script_id": receipt["id"], "artifact_id": receipt["artifacts"][0]["id"], "availability_policy": "user_asserted"})
            self.assertEqual(len(self.store.datasets()), count)

    def test_csv_numeric_conversion_is_explicit_and_does_not_change_identifiers(self):
        receipt = self.run_code(data=b"symbol,postal,feature,trade,missing\n001,01234,2.5,true,\n", media="text/csv")
        body = {"script_id": receipt["id"], "artifact_id": receipt["artifacts"][0]["id"]}
        untyped = self.service.publish_research_artifact(body)
        self.assertEqual(self.store.dataset(untyped["id"])["records"][0]["feature"], "2.5")
        types = {"feature": "number", "trade": "boolean", "missing": "integer"}
        typed = self.service.publish_research_artifact({**body, "column_types": types})
        row = self.store.dataset(typed["id"])["records"][0]
        self.assertEqual((row["symbol"], row["postal"], row["feature"], row["trade"], row["missing"]), ("001", "01234", 2.5, True, None))
        self.assertEqual(typed["provenance"]["column_types"], types)
        with self.assertRaisesRegex(ValueError, "invalid integer"):
            self.service.publish_research_artifact({**body, "column_types": {"feature": "integer"}})

    def test_actual_raw_envelope_is_decoded_and_asset_collisions_rejected(self):
        image = b"\x89PNG\r\n\x1a\n" + b"retained-pixels"
        snapshot = self.store.save_dataset({"source_id": "image", "records": [{"image_sha256": hashlib.sha256(image).hexdigest()}],
            "raw": json.dumps({"image_base64": base64.b64encode(image).decode()})})
        body = {**self.body, "dataset_ids": [snapshot["id"]], "asset_selections": [{"dataset_id": snapshot["id"]}]}
        with patch("quantlab.research_runtime.run_script", return_value=runtime_result()) as run:
            self.service.run_research_script(body)
        self.assertEqual(run.call_args.kwargs["assets"][0]["data"], image)
        for selections in ([{"dataset_id": snapshot["id"], "name": "CON.png"}], body["asset_selections"] * 2):
            with self.assertRaises(ValueError):
                self.service.save_research_script({**body, "asset_selections": selections})

    def test_parent_code_corruption_prevents_reopen_and_revise(self):
        draft = self.service.save_research_script(self.body)
        revision = self.service.save_research_script({**self.body, "parent_script_id": draft["id"]})
        self.assertEqual(revision["parent_receipt_hash"], draft["receipt_hash"])
        source_hash = draft["source_blob_hash"]
        # Corrupt the blob itself, without changing its content-addressed name.
        blob = self.store.home / "blobs" / (source_hash + ".json")
        self.assertTrue(blob.exists())
        blob.write_bytes(b'{}')
        with self.assertRaises(RuntimeError):
            self.service.research_script(revision["id"])


class ResearchScriptAPITests(unittest.TestCase):
    def test_authenticated_code_artifact_and_publish_routes(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(folder)
            server, _ = make_server(0, folder)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = "http://127.0.0.1:" + str(server.server_port)
                client = APIClient(base, api_token(service.store))
                draft = client.save_research_script("print('saved')", language="cpp")
                self.assertEqual(client.research_script(draft["id"])["code"], "print('saved')")
                with patch("quantlab.research_runtime.run_script", return_value=runtime_result()):
                    receipt = client.run_research_script("print('output')")
                artifact = receipt["artifacts"][0]
                self.assertEqual(client.research_artifact(receipt["id"], artifact["id"]), runtime_result()["artifacts"][0]["data"])
                self.assertEqual(client.publish_research_artifact(receipt["id"], artifact["id"])["count"], 1)
                with self.assertRaises(error.HTTPError) as rejected:
                    request.urlopen(base + "/api/research/artifacts/" + receipt["id"] + "/" + artifact["id"])
                self.assertEqual(rejected.exception.code, 401)
                rejected.exception.close()
                with self.assertRaises(error.HTTPError) as rejected:
                    client.request("/api/research/scripts/" + receipt["id"] + "/extra")
                self.assertEqual(rejected.exception.code, 400)
                rejected.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()
