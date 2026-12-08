import base64
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from quantlab import research_runtime as runtime


def dataset(records=None):
    records = [{"x": 1, "y": 3}, {"x": 2, "y": 5}] if records is None else records
    raw = {"source": "test", "rows": records}
    return {"id": "fixture", "records": records, "raw": raw,
            "records_hash": runtime._sha(runtime._canonical(records)), "raw_hash": runtime._sha(runtime._canonical(raw))}


def tar_bytes(entries):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        for name, value in entries:
            if isinstance(value, tarfile.TarInfo):
                archive.addfile(value)
            else:
                member = tarfile.TarInfo(name)
                member.size = len(value)
                archive.addfile(member, io.BytesIO(value))
    return output.getvalue()


class RuntimeBoundaryTests(unittest.TestCase):
    def test_stage_frozen_records_raw_and_asset(self):
        image = b"II*\x00" + b"pixels"
        asset = {"name": "imagery/a.tif", "data": image, "media_type": "image/tiff", "sha256": runtime._sha(image), "dataset_id": "fixture"}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, hashes = runtime._stage(root, "print('test')", "python", {"threshold": 2}, [dataset()], [asset])
            self.assertEqual((root / "assets/imagery/a.tif").read_bytes(), image)
            self.assertEqual(json.loads((root / "datasets/fixture/raw.json").read_text())["source"], "test")
            self.assertEqual(manifest["datasets"][0]["sql_table"], "dataset_1")
            self.assertEqual(manifest["assets"][0]["path"], "/data/assets/imagery/a.tif")
            self.assertEqual(hashes["assets/imagery/a.tif"], asset["sha256"])

    def test_dataset_tamper_and_unknown_fields_rejected(self):
        for item in ({**dataset(), "records_hash": "0" * 64}, {**dataset(), "host_path": "secret"}, {**dataset(), "raw": None}):
            with self.subTest(item=list(item)):
                with tempfile.TemporaryDirectory() as temporary, self.assertRaises(ValueError):
                    runtime._stage(Path(temporary), "pass", "python", {}, [item], [])

    def test_duplicate_dataset_ids_rejected(self):
        for second in (dataset(), {**dataset(), "id": "FIXTURE"}):
            with tempfile.TemporaryDirectory() as temporary, self.assertRaises(ValueError):
                runtime._stage(Path(temporary), "pass", "python", {}, [dataset(), second], [])

    def test_asset_case_and_path_prefix_collisions_rejected(self):
        item = {"name": "image.tif", "data": b"x", "media_type": "image/tiff", "sha256": runtime._sha(b"x"), "dataset_id": "fixture"}
        for names in (("image.tif", "IMAGE.tif"), ("image.tif", "image.tif/child.tif"), ("image.tif/child.tif", "image.tif"), ("A/a.tif", "a/b.tif")):
            with self.subTest(names=names), tempfile.TemporaryDirectory() as temporary, self.assertRaises(ValueError):
                runtime._stage(Path(temporary), "pass", "python", {}, [dataset()], [{**item, "name": name} for name in names])

    def test_assets_require_exact_hash_and_selected_parent(self):
        item = {"name": "image.tif", "data": b"x", "media_type": "image/tiff", "sha256": runtime._sha(b"x"), "dataset_id": "fixture"}
        for change in ({"sha256": "0" * 64}, {"dataset_id": "missing"}, {"data": "not bytes"}, {"media_type": "text/html"}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary, self.assertRaises(ValueError):
                runtime._stage(Path(temporary), "pass", "python", {}, [dataset()], [{**item, **change}])

    def test_names_reject_traversal_devices_and_ambiguous_paths(self):
        for name in ("../secret", "/root/secret", "a\\b", "a/../b", "C:/secret", "a//b", "a/./b", "NUL.json", "a/COM1.txt", "a.", "a\n.csv"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                runtime._name(name)

    def test_no_docker_for_invalid_language_or_parameters(self):
        with patch.object(runtime, "_docker") as docker:
            for kwargs in ({"language": "bash"}, {"inputs": {"x": float("nan")}}, {"timeout_seconds": True}, {"timeout_seconds": 301}):
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    runtime.run_script("pass", **kwargs)
            docker.assert_not_called()

    def test_csv_and_json_tables_have_host_validated_schema(self):
        artifacts, metrics = runtime._artifacts(tar_bytes([
            ("features.csv", b"x,y\n1,2\n3,4\n"),
            ("rows.json", b'[{"x":1,"y":2}]'),
            ("manifest.json", b'{"artifacts":[{"name":"features.csv","kind":"feature_table"}],"metrics":{"accuracy":0.75}}'),
        ]))
        self.assertEqual(metrics, {"accuracy": .75})
        self.assertEqual(artifacts[0]["kind"], "feature_table")
        self.assertEqual(artifacts[0]["schema"]["row_count"], 2)
        self.assertEqual(artifacts[1]["schema"]["columns"], ["x", "y"])

    def test_outputs_reject_symlinks_hardlinks_and_devices(self):
        for entry_type in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.FIFOTYPE):
            entry = tarfile.TarInfo("unsafe.csv")
            entry.type = entry_type
            entry.linkname = "/etc/passwd"
            with self.subTest(entry_type=entry_type), self.assertRaises(ValueError):
                runtime._artifacts(tar_bytes([("unsafe.csv", entry)]))

    def test_outputs_reject_duplicate_and_traversal_names(self):
        for entries in ([('../outside.csv', b'x\n1\n')], [('a.csv', b'x\n1\n'), ('a.csv', b'x\n2\n')]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                runtime._artifacts(tar_bytes(entries))

    def test_outputs_reject_active_content_invalid_binary_and_nonfinite_json(self):
        for name, data in (("run.py", b"print(1)"), ("page.html", b"<script>"), ("plot.svg", b"<svg/>"), ("a.png", b"not PNG"),
                           ("a.tif", b"not TIFF"), ("a.parquet", b"not parquet"), ("a.json", b'{"x":NaN}')):
            with self.subTest(name=name), self.assertRaises(ValueError):
                runtime._artifacts(tar_bytes([(name, data)]))

    def test_csv_shape_and_json_table_columns_rejected(self):
        for name, data in (("a.csv", b"x,x\n1,2\n"), ("a.csv", b"x,y\n1\n"), ("a.csv", b"x\n\xff\n"),
                           ("a.json", b'[{"x":1},{"y":2}]')):
            with self.subTest(data=data), self.assertRaises(ValueError):
                runtime._artifacts(tar_bytes([(name, data)]))

    def test_manifest_cannot_declare_missing_file_or_unvalidated_table(self):
        for description in ({"artifacts": [{"name": "missing.csv"}]}, {"artifacts": [{"name": "a.json", "kind": "feature_table"}]},
                            {"metrics": {"x": "not numeric"}}, {"unknown": "field"}):
            with self.subTest(description=description), self.assertRaises(ValueError):
                runtime._artifacts(tar_bytes([("a.json", b'{"x":1}'), ("manifest.json", json.dumps(description).encode())]))

    def test_image_validation_scope_is_not_claimed_as_decoding(self):
        data = b"II*\x00" + b"opaque TIFF payload"
        artifact = runtime._artifacts(tar_bytes([("a.tif", data)]))[0][0]
        self.assertEqual(artifact["validation_scope"], "file_signature_and_hash")
        self.assertEqual(artifact["sha256"], hashlib.sha256(data).hexdigest())

    def test_output_file_count_and_byte_bounds(self):
        with patch.object(runtime, "MAX_FILE_BYTES", 2), self.assertRaises(ValueError):
            runtime._artifacts(tar_bytes([("a.json", b"null")]))
        with patch.object(runtime, "MAX_FILES", 1), self.assertRaises(ValueError):
            runtime._artifacts(tar_bytes([("a.json", b"null"), ("b.json", b"null")]))

    def test_unbuilt_image_is_not_automatically_built(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(runtime, "_docker") as docker:
            result = runtime.status(runtime_home=temporary)
            self.assertFalse(result["ready"])
            self.assertFalse(result["policy"]["host_fallback"])
            docker.assert_not_called()

    def test_subprocess_log_budget_and_timeout(self):
        import sys
        result = runtime._process([sys.executable, "-c", "print('x'*100000)"], limit=1024)
        self.assertTrue(result["overflow"])
        self.assertLessEqual(len(result["stdout"]) + len(result["stderr"]), 1024)
        result = runtime._process([sys.executable, "-c", "import time; time.sleep(10)"], timeout=.1)
        self.assertTrue(result["timeout"])

    def test_changed_recipe_or_unverified_image_receipt_is_not_ready(self):
        with tempfile.TemporaryDirectory() as temporary:
            location = Path(temporary) / 'research-runtime'
            location.mkdir()
            (location / 'image-receipt.json').write_text(json.dumps({'schema':'quantlab2.research-image-build.v1','recipe':{'sha256':'wrong'}}))
            with patch.object(runtime, '_docker') as docker:
                self.assertFalse(runtime.status(runtime_home=temporary)['ready'])
                docker.assert_not_called()

    def test_missing_cleanup_command_does_not_hide_failed_cleanup(self):
        image = 'sha256:' + '1' * 64
        def operation(*arguments, **kwargs):
            if arguments[0] == 'rm':
                raise runtime.RuntimeUnavailable('Docker could not be started')
            return {'returncode':0,'stdout':b'', 'stderr':b'', 'timeout':False,'overflow':False}
        with patch.object(runtime, '_identity', return_value={'image_id':image,'recipe':{}}), \
             patch.object(runtime, '_control', return_value=b''), patch.object(runtime, '_docker', side_effect=operation):
            result = runtime.run_script('pass')
        self.assertFalse(result['receipt']['cleanup_complete'])
        self.assertIn('receipt_hash', result['receipt'])


@unittest.skipUnless(os.environ.get("QUANTLAB_RESEARCH_LIVE_HOME"), "explicitly built Docker runtime required")
class RealRuntimeTests(unittest.TestCase):
    def run_job(self, code, **kwargs):
        return runtime.run_script(code, runtime_home=os.environ["QUANTLAB_RESEARCH_LIVE_HOME"], **kwargs)

    def assert_success(self, result):
        self.assertEqual(result["receipt"]["status"], "succeeded", result["receipt"])
        self.assertTrue(result["receipt"]["cleanup_complete"])
        receipt = result["receipt"]
        self.assertEqual(receipt["receipt_hash"], runtime._sha(runtime._canonical({k: v for k, v in receipt.items() if k != "receipt_hash"})))

    def test_python_tiff_pixels_statistical_features_and_plot(self):
        # A real TIFF is created by the pinned Pillow package, then processed as an explicit input asset.
        created = self.run_job("from PIL import Image\nImage.new('L',(2048,2048),100).save('/outputs/source.tif')")
        self.assert_success(created)
        image = created["artifacts"][0]
        self.assertGreater(len(image["data"]), 1024 * 1024)
        asset = {"name": "source.tif", "data": image["data"], "sha256": image["sha256"], "media_type": image["media_type"], "dataset_id": "fixture"}
        code = """import json
from pathlib import Path
import numpy as np,pandas as pd
from PIL import Image
import matplotlib.pyplot as plt
from sklearn.linear_model import LinearRegression
manifest=json.loads(Path('/data/manifest.json').read_text())
pixels=np.asarray(Image.open(manifest['assets'][0]['path']))
frame=pd.DataFrame(json.loads(Path(manifest['datasets'][0]['records_path']).read_text()))
model=LinearRegression().fit(frame[['x']],frame['y'])
frame['prediction']=model.predict(frame[['x']]); frame['pixel_mean']=float(pixels.mean())
frame.to_csv('/outputs/features.csv',index=False)
plt.plot(frame.x,frame.prediction);plt.savefig('/outputs/plot.png')
Path('/outputs/manifest.json').write_text(json.dumps({'artifacts':[{'name':'features.csv','kind':'feature_table'}],'metrics':{'pixel_mean':float(pixels.mean())}}))
"""
        result = self.run_job(code, datasets=[dataset()], assets=[asset])
        self.assert_success(result)
        self.assertEqual(result["receipt"]["metrics"]["pixel_mean"], 100.)
        self.assertEqual([a["name"] for a in result["artifacts"]], ["features.csv", "plot.png"])
        self.assertIn(b"100.0", result["artifacts"][0]["data"])

    def test_sql_saved_dataset_query(self):
        result = self.run_job("SELECT x, y, y-x AS feature FROM dataset_1 ORDER BY x", language="sql", datasets=[dataset()])
        self.assert_success(result)
        self.assertEqual(result["artifacts"][0]["data"], b"x,y,feature\n1,3,2\n2,5,3\n")

    def test_cpp_eigen_and_json(self):
        result = self.run_job('''#include <fstream>
#include <nlohmann/json.hpp>
#include <Eigen/Dense>
int main(){std::ifstream f("/data/datasets/fixture/records.json");nlohmann::json r;f>>r; Eigen::Vector2d x(r[0]["x"].get<double>(),r[1]["x"].get<double>()); std::ofstream o("/outputs/features.csv");o<<"sum,squared_norm\\n"<<x.sum()<<","<<x.squaredNorm()<<"\\n";}
''', language="cpp", datasets=[dataset()], timeout_seconds=60)
        self.assert_success(result)
        self.assertEqual(result["artifacts"][0]["data"], b"sum,squared_norm\n3,5\n")

    def test_isolation_network_readonly_no_credentials(self):
        code = """import os,socket,json
from pathlib import Path
checks={'uid':os.getuid(),'secret':os.environ.get('QUANTLAB_TEST_HOST_SECRET')}
status=Path('/proc/self/status').read_text()
checks['no_new_privileges']='NoNewPrivs:\t1' in status
checks['no_capabilities']='CapEff:\t0000000000000000' in status
try:Path('/data/input.json').write_text('changed');checks['readonly']=False
except OSError:checks['readonly']=True
try:socket.create_connection(('1.1.1.1',443),timeout=.2);checks['network']=True
except OSError:checks['network']=False
Path('/outputs/checks.json').write_text(json.dumps(checks))
"""
        with patch.dict(os.environ, {"QUANTLAB_TEST_HOST_SECRET": "never-forward-this"}):
            result = self.run_job(code)
        self.assert_success(result)
        self.assertEqual(json.loads(result["artifacts"][0]["data"]), {"uid": 65534, "secret": None, "readonly": True, "network": False, "no_new_privileges":True, "no_capabilities":True})

    def test_scientific_solver_nlp_and_parquet_work_offline(self):
        code = """import json
from pathlib import Path
import numpy as np,pandas as pd,cvxpy as cp,statsmodels.api as sm
from scipy import stats
from nltk.tokenize import wordpunct_tokenize
x=np.arange(1,6,dtype=float);y=1+2*x
fit=sm.OLS(y,sm.add_constant(x)).fit()
w=cp.Variable(2);problem=cp.Problem(cp.Minimize(cp.sum_squares(w-np.array([.3,.7]))),[w>=0,cp.sum(w)==1]);problem.solve(solver='CLARABEL')
assert problem.status=='optimal'
frame=pd.DataFrame([{'intercept':float(fit.params[0]),'slope':float(fit.params[1]),'w0':float(w.value[0]),'tokens':len(wordpunct_tokenize('research, offline.')),'pvalue':float(stats.pearsonr(x,y).pvalue)}])
frame.to_csv('/outputs/science.csv',index=False);frame.to_parquet('/outputs/science.parquet',index=False)
Path('/outputs/manifest.json').write_text(json.dumps({'metrics':{'slope':float(fit.params[1]),'w0':float(w.value[0])}}))
"""
        result = self.run_job(code)
        self.assert_success(result)
        self.assertAlmostEqual(result['receipt']['metrics']['slope'],2.)
        self.assertAlmostEqual(result['receipt']['metrics']['w0'],.3,places=5)
        self.assertEqual([a['name'] for a in result['artifacts']],['science.csv','science.parquet'])

    def test_timeout_compile_failure_and_unsafe_output_cleanup(self):
        for code, options, expected in (("import time;time.sleep(20)", {"timeout_seconds": 1}, "timeout"),
                                        ("this is not c++", {"language": "cpp"}, "failed"),
                                        ("print('x'*2000000)", {}, "output_limit"),
                                        ("import os;os.symlink('/etc/passwd','/outputs/secret.csv')", {}, "artifact_error")):
            with self.subTest(expected=expected):
                result = self.run_job(code, **options)
                self.assertEqual(result["receipt"]["status"], expected, result["receipt"])
                self.assertTrue(result["receipt"]["cleanup_complete"])
                self.assertEqual(result["artifacts"], [])


if __name__ == '__main__':
    unittest.main()
