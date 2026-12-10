"""Tour coverage, durable opt-in progress, privacy and bundled manual boundaries."""
import concurrent.futures,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from quantlab import learning,native
from quantlab.service import Service

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.service=Service(Path(self.temp.name)/'state')

    def test_full_public_registry_coverage_and_honest_time_estimate(self):
        manifest=self.service.learning();steps=learning._steps(manifest)
        self.assertEqual({s['method_id'] for s in steps if 'method_id' in s},{m['id'] for m in native.definitions()})
        self.assertEqual({s['source_id'] for s in steps if 'source_id' in s},{s.get('id',s.get('source_id')) for s in self.service.catalog()})
        self.assertEqual(len({s['id'] for s in steps}),len(steps))
        self.assertEqual(manifest['coverage']['methods'],len(native.definitions()));self.assertEqual(manifest['coverage']['sources'],len(self.service.catalog()))
        self.assertGreaterEqual(manifest['estimated_minutes']['min'],sum(s.get('minutes',.5) for s in steps))
        self.assertGreaterEqual(manifest['estimated_minutes']['max'],manifest['estimated_minutes']['min'])
        self.assertGreater(manifest['estimated_minutes']['min'],60)
        self.assertEqual(len([s for s in steps if s['id'].startswith('command-')]),manifest['coverage']['commands'])

    def test_inspection_never_executes_research_fetches_or_reads_credentials(self):
        self.service.store.set_setting('unrelated_private_setting','SYNTHETIC-DO-NOT-EXPORT')
        with patch.object(self.service,'fetch',side_effect=AssertionError('unexpected provider request')),patch.object(self.service,'run',side_effect=AssertionError('unexpected calculation')),patch.object(self.service.store,'credentials',side_effect=AssertionError('unexpected vault read')):
            manifest=self.service.learning()
            for document in manifest['manuals']:
                text=self.service.learning_manual(document['id'])['markdown']
                self.assertNotIn('SYNTHETIC-DO-NOT-EXPORT',text)
        self.assertIsNone(self.service.store.setting(learning.SETTING))
        self.assertEqual(self.service.store.datasets(),[]);self.assertEqual(self.service.store.experiments(),[])

    def test_opt_in_pause_restart_and_decline_survive_service_restart(self):
        steps=learning._steps(self.service.learning());step=steps[5]['id']
        self.assertEqual(self.service.learning()['progress']['status'],'new')
        self.service.learning_progress({'action':'accept'})
        self.service.learning_progress({'action':'visit','step_id':step})
        self.service.learning_progress({'action':'later'})
        other=Service(self.service.store.home);p=other.learning()['progress']
        self.assertEqual(p['status'],'later');self.assertEqual(p['step_id'],step);self.assertEqual(p['visited_step_ids'],[step])
        other.learning_progress({'action':'decline'});self.assertEqual(self.service.learning()['progress']['status'],'declined')
        other.learning_progress({'action':'reset'});self.assertEqual(self.service.learning()['progress']['visited_step_ids'],[])

    def test_completion_does_not_fabricate_visits(self):
        first=learning._steps(self.service.learning())[0]['id']
        self.service.learning_progress({'action':'visit','step_id':first})
        result=self.service.learning_progress({'action':'complete'})
        self.assertEqual(result['status'],'complete');self.assertEqual(result['visited_step_ids'],[first])

    def test_workspace_progress_is_isolated(self):
        self.service.learning_progress({'action':'decline'})
        other=Service(Path(self.temp.name)/'different-workspace')
        self.assertEqual(other.learning()['progress']['status'],'new')

    def test_parallel_visits_merge_without_loss(self):
        ids=[s['id'] for s in learning._steps(self.service.learning())[:8]]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda step:self.service.learning_progress({'action':'visit','step_id':step}),ids))
        self.assertEqual(set(self.service.learning()['progress']['visited_step_ids']),set(ids))

    def test_unknown_actions_steps_and_extra_fields_leave_progress_unchanged(self):
        self.service.learning_progress({'action':'accept'});before=self.service.store.setting(learning.SETTING)
        for body in ({'action':[]},{'action':'unknown'},{'action':'visit'},{'action':'visit','step_id':'does-not-exist'},{'action':'accept','credential':'do-not-save'},{'action':'visit','step_id':{}},[]):
            with self.subTest(body=body),self.assertRaises(ValueError):self.service.learning_progress(body)
        self.assertEqual(self.service.store.setting(learning.SETTING),before)

    def test_stale_or_corrupt_setting_values_do_not_leak_or_block_help(self):
        self.service.store.set_setting(learning.SETTING,{'status':{},'step_id':[],'visited_step_ids':['not-a-step',{},'not-a-step']})
        progress=self.service.learning()['progress'];self.assertEqual(progress['status'],'new');self.assertEqual(progress['visited_step_ids'],[])
        self.service.learning_progress({'action':'accept'})
        self.assertEqual(self.service.learning()['progress']['status'],'accepted')

    def test_manual_paths_are_whitelisted_and_complete_reference_is_available(self):
        for identifier in ('../.env','../../README.md','%2e%2e%2f.env','USER_MANUAL.md','unknown'):
            with self.assertRaises(KeyError):self.service.learning_manual(identifier)
        reference=self.service.learning_manual('reference')['markdown']
        for method in native.definitions():self.assertIn('### '+method['id']+' — ',reference)
        for source in self.service.catalog():self.assertIn('### '+source.get('id',source.get('source_id'))+' — ',reference)
        self.assertIn('### export-strategy',reference)
        self.assertNotIn(learning.REFERENCE_MARKER,reference)

    def test_manual_images_stay_inside_the_manual_image_folder(self):
        name, data, mime = learning.manual_image('study-shipping-results.png')
        self.assertEqual(name, 'study-shipping-results.png')
        self.assertEqual(mime, 'image/png')
        self.assertTrue(data.startswith(b'\x89PNG'))
        for bad in ('../USER_MANUAL.md', '..\\USER_MANUAL.md', 'nope.png', '.env', 'study-shipping-results.png/../../.env'):
            with self.subTest(name=bad), self.assertRaises(KeyError):
                learning.manual_image(bad)

    def test_manual_filename_cannot_escape_bundled_folder(self):
        manifest={'manuals':[{'id':'bad','title':'Bad','filename':'../../.env'}]}
        with patch.object(learning,'content',return_value=manifest),self.assertRaises(RuntimeError):self.service.learning_manual('bad')

if __name__=='__main__':unittest.main()
