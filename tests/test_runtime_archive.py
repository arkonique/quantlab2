import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quantlab import research_runtime, runtime_archive
from quantlab.store import canonical, digest


class RuntimeArchiveTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix='quantlab-runtime-archive-');self.addCleanup(folder.cleanup)
        self.store=SimpleNamespace(home=Path(folder.name))
        self.receipt={'runtime_sha256':hashlib.sha256(Path(research_runtime.__file__).read_bytes()).hexdigest(),
                      'recipe':research_runtime._recipe(),'image_id':'sha256:'+'1'*64}
        build=self.store.home/'research-runtime';build.mkdir()
        self.build={'schema':'quantlab2.research-image-build.v1','image_id':self.receipt['image_id'],'recipe':self.receipt['recipe'],
                    'packages':{},'platform':'linux/amd64'}
        (build/'image-receipt.json').write_bytes(canonical(self.build))

    def test_archive_is_exact_idempotent_and_loads_separate_modules_without_shared_global_changes(self):
        original_recipe=research_runtime.RECIPE
        first=runtime_archive.capture(self.store,self.receipt)
        self.assertEqual(first,runtime_archive.capture(self.store,self.receipt))
        left,home=runtime_archive.instance(self.store,self.receipt)
        right,_=runtime_archive.instance(self.store,self.receipt)
        self.assertIsNot(left,right);self.assertIsNot(left,research_runtime)
        self.assertEqual(research_runtime.RECIPE,original_recipe)
        self.assertEqual(left._recipe(),self.receipt['recipe'])
        self.assertEqual(hashlib.sha256(Path(left.__file__).read_bytes()).hexdigest(),self.receipt['runtime_sha256'])
        self.assertEqual(json.loads((home/'research-runtime/image-receipt.json').read_bytes()),self.build)
        self.assertEqual(first['receipt_hash'],digest({key:value for key,value in first.items() if key!='receipt_hash'}))

    def test_tampering_in_runtime_recipe_or_build_receipt_blocks_loading_before_any_docker_call(self):
        for target in ['research_runtime.py','recipe/sql_runner.py','research-runtime/image-receipt.json']:
            with self.subTest(target=target):
                runtime_archive.capture(self.store,self.receipt)
                module,home=runtime_archive.instance(self.store,self.receipt)
                path=home/target;original=path.read_bytes();path.write_bytes(b'changed')
                with patch.object(research_runtime,'_docker',side_effect=AssertionError('No Docker call')):
                    with self.assertRaisesRegex(RuntimeError,'archive is unavailable or invalid'):
                        runtime_archive.instance(self.store,self.receipt)
                path.write_bytes(original)

    def test_unmatched_runtime_image_or_recipe_cannot_select_another_archive(self):
        runtime_archive.capture(self.store,self.receipt)
        for changed in [{**self.receipt,'image_id':'sha256:'+'2'*64},{**self.receipt,'runtime_sha256':'0'*64}]:
            with self.subTest(identity=changed['image_id']),self.assertRaises(RuntimeError):
                runtime_archive.instance(self.store,changed)
        with self.assertRaises(RuntimeError):
            runtime_archive.capture(self.store,{**self.receipt,'runtime_sha256':'0'*64})

    def test_linked_archive_file_is_rejected_even_when_its_bytes_match(self):
        runtime_archive.capture(self.store,self.receipt)
        module,home=runtime_archive.instance(self.store,self.receipt)
        source=home/'research_runtime.py';linked=self.store.home/'linked.py'
        os.link(source,linked)
        with self.assertRaises(RuntimeError):
            runtime_archive.instance(self.store,self.receipt)
        linked.unlink()
        self.assertEqual(runtime_archive.instance(self.store,self.receipt)[0]._recipe(),self.receipt['recipe'])


if __name__=='__main__':unittest.main()
