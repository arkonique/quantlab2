"""Recovery includes exact runtime evidence, never Docker image binaries."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from quantlab import backup,research_runtime,runtime_archive
from quantlab.cli import execute,parser
from quantlab.store import Store,canonical,digest


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix='quantlab-backup-test-');self.addCleanup(folder.cleanup)
        self.root=Path(folder.name);self.store=Store(self.root/'state')
        self.blob=self.store.blob({'simulated':True,'value':17})
        self.code=b'# explicitly synthetic retained engine\n'
        self.engine=self.store.home/'engines'/(hashlib.sha256(self.code).hexdigest()+'.py')
        self.engine.write_bytes(self.code)

    def runtime(self):
        identity={'runtime_sha256':hashlib.sha256(Path(research_runtime.__file__).read_bytes()).hexdigest(),
                  'recipe':research_runtime._recipe(),'image_id':'sha256:'+'1'*64}
        directory=self.store.home/'research-runtime';directory.mkdir(exist_ok=True)
        receipt={'schema':'quantlab2.research-image-build.v1','image_id':identity['image_id'],'recipe':identity['recipe'],
                 'packages':{'pypdf':'7.3.1'},'platform':'linux/amd64'}
        (directory/'image-receipt.json').write_bytes(canonical(receipt))
        runtime_archive.capture(self.store,identity)
        return identity,directory/'archives'/digest(identity)

    def test_basic_backup_cli_and_cold_restore_keep_legacy_state_and_exact_member_hashes(self):
        target=self.root/'state.zip';output=io.StringIO()
        with redirect_stdout(output):execute(parser().parse_args(['--home',str(self.store.home),'backup',str(target)]))
        report=json.loads(output.getvalue());self.assertTrue(report['verified']);self.assertEqual(report['runtime_files'],0)
        result=backup.restore(target,self.root/'restored')
        restored=Store(result['restored'])
        self.assertEqual(restored.read_blob(self.blob),{'simulated':True,'value':17})
        self.assertEqual((restored.home/'engines'/self.engine.name).read_bytes(),self.code)
        with zipfile.ZipFile(target) as archive:
            self.assertIsNone(archive.testzip())
            manifest=json.loads(archive.read('backup-manifest.json'))
            self.assertEqual(manifest['receipt_hash'],report['manifest_hash'])
            self.assertEqual(manifest['receipt_hash'],digest({key:value for key,value in manifest.items() if key!='receipt_hash'}))

    def test_retained_runtime_source_recipe_and_image_receipt_restore_without_docker_or_network(self):
        identity,original=self.runtime();target=self.root/'runtime.zip'
        with patch.object(research_runtime,'_docker',side_effect=AssertionError('No Docker call during backup/restore')):
            report=backup.create(self.store,target)
            self.assertEqual(report['runtime_files'],9)
            backup.restore(target,self.root/'restored')
            restored=Store(self.root/'restored')
            module,path=runtime_archive.instance(restored,identity)
            self.assertEqual(module._recipe(),identity['recipe'])
            self.assertEqual(hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),identity['runtime_sha256'])
            self.assertEqual((path/'archive.json').read_bytes(),(original/'archive.json').read_bytes())
            self.assertEqual((restored.home/'research-runtime/image-receipt.json').read_bytes(),
                             (self.store.home/'research-runtime/image-receipt.json').read_bytes())
        with zipfile.ZipFile(target) as archive:
            self.assertFalse(any(name.endswith(('.tar','.sock','.vhdx')) for name in archive.namelist()))

    def test_tampered_archive_source_or_manifest_reject_before_final_backup_is_published(self):
        identity,path=self.runtime()
        for relative in ('research_runtime.py','recipe/sql_runner.py','archive.json','research-runtime/image-receipt.json'):
            with self.subTest(relative=relative):
                member=path/relative;original=member.read_bytes();member.write_bytes(b'tampered')
                destination=self.root/'rejected.zip'
                with self.assertRaises((RuntimeError,ValueError)):backup.create(self.store,destination)
                self.assertFalse(destination.exists());member.write_bytes(original)

    def test_bad_current_image_receipt_or_unknown_archive_file_is_not_blindly_copied(self):
        identity,path=self.runtime();receipt=self.store.home/'research-runtime/image-receipt.json'
        original=receipt.read_bytes();invalid=json.loads(original);invalid['recipe']['sha256']='0'*64
        receipt.write_bytes(canonical(invalid))
        with self.assertRaises(RuntimeError):backup.create(self.store,self.root/'bad-receipt.zip')
        receipt.write_bytes(original);(path/'unexpected.py').write_text('must not be archived',encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError,'Unexpected file'):backup.create(self.store,self.root/'bad-extra.zip')

    def test_existing_backup_and_restore_destinations_are_preserved(self):
        target=self.root/'preserved.zip';target.write_bytes(b'original')
        with self.assertRaises(FileExistsError):backup.create(self.store,target)
        self.assertEqual(target.read_bytes(),b'original')
        valid=self.root/'valid.zip';backup.create(self.store,valid)
        destination=self.root/'already';destination.mkdir();(destination/'sentinel').write_bytes(b'keep')
        with self.assertRaises(FileExistsError):backup.restore(valid,destination)
        self.assertEqual((destination/'sentinel').read_bytes(),b'keep')

    def test_real_cli_restore_roundtrip_never_opens_default_state_or_overwrites_destination(self):
        self.runtime();target=self.root/'cli.zip';destination=self.root/'cli-restored'
        environment=os.environ.copy();environment['QUANTLAB_HOME']=str(self.root/'must-not-open')
        base=[sys.executable,'-m','quantlab']
        created=subprocess.run([*base,'--home',str(self.store.home),'backup',str(target)],capture_output=True,text=True,
                               cwd=Path(__file__).resolve().parents[1],env=environment,timeout=30)
        self.assertEqual(created.returncode,0,created.stderr)
        restored=subprocess.run([*base,'restore',str(target),'--destination',str(destination)],capture_output=True,text=True,
                                cwd=Path(__file__).resolve().parents[1],env=environment,timeout=30)
        self.assertEqual(restored.returncode,0,restored.stderr);self.assertTrue(json.loads(restored.stdout)['verified'])
        self.assertFalse((self.root/'must-not-open').exists())
        self.assertEqual(Store(destination).read_blob(self.blob),{'simulated':True,'value':17})
        marker=destination/'preserved.txt';marker.write_bytes(b'keep recovered state')
        duplicate=subprocess.run([*base,'restore',str(target),'--destination',str(destination)],capture_output=True,text=True,
                                 cwd=Path(__file__).resolve().parents[1],env=environment,timeout=30)
        self.assertEqual(duplicate.returncode,1)
        self.assertIn('already exists',duplicate.stderr)
        self.assertEqual(marker.read_bytes(),b'keep recovered state')

    def test_bad_content_addressed_blob_rejects_without_partial_final_archive(self):
        path=self.store.home/'blobs'/(self.blob+'.json');path.write_bytes(b'{}')
        target=self.root/'bad-blob.zip'
        with self.assertRaisesRegex(RuntimeError,'content-addressed'):backup.create(self.store,target)
        self.assertFalse(target.exists());self.assertFalse(list(self.root.glob('.quantlab-backup-*')))

    def test_resealed_zip_cannot_smuggle_changed_runtime_code_or_unsafe_paths(self):
        identity,path=self.runtime();original=self.root/'original.zip';backup.create(self.store,original)
        with zipfile.ZipFile(original) as archive:members={name:archive.read(name) for name in archive.namelist()}
        runtime_name='research-runtime/archives/'+digest(identity)+'/research_runtime.py'
        for changed_name,payload in ((runtime_name,b'print("not original")'),('../outside',b'bad')):
            with self.subTest(changed_name=changed_name):
                revised=dict(members);revised[changed_name]=payload
                manifest=json.loads(revised['backup-manifest.json'])
                manifest['members'][changed_name]={'sha256':hashlib.sha256(payload).hexdigest(),'bytes':len(payload)}
                manifest['receipt_hash']=digest({key:value for key,value in manifest.items() if key!='receipt_hash'})
                revised['backup-manifest.json']=canonical(manifest)
                target=self.root/('bad-'+str(len(changed_name))+'.zip')
                with zipfile.ZipFile(target,'w') as archive:
                    for name,value in revised.items():archive.writestr(name,value)
                destination=self.root/('restore-'+str(len(changed_name)))
                with self.assertRaises(RuntimeError):backup.restore(target,destination)
                self.assertFalse(destination.exists());self.assertFalse((self.root/'outside').exists())


if __name__=='__main__':unittest.main()
