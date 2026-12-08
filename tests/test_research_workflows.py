from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from quantlab import research_workflows as workflows
from quantlab.service import Service
from quantlab.store import digest


def clock(day):
    return (datetime(2025,1,1,tzinfo=timezone.utc)+timedelta(days=day)).isoformat()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='quantlab-research-workflow-')
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.service = Service(self.home)
        self.rows = [{'symbol':'EXAMPLE','feature':float(i),'target':2.*i+1,'event_time':clock(i),'available_at':clock(i),
                      'label_end':clock(i+1),'retrieved_at':clock(50),'known_from':clock(50)} for i in range(8)]

    def fetch(self, request):
        return self.service.store.save_dataset({'source_id':'frozen_fixture','records':deepcopy(self.rows),
            'raw':{'unmodified':deepcopy(self.rows)},'provenance':{'module_hashes':{'fixture':'1'*64}}},request.get('name'))

    def basic_spec(self):
        return {'name':'Frozen source to native fit','steps':[
            {'id':'source','operation':'fetch','source_id':'fixture','params':{}},
            {'id':'table','operation':'prepare','dataset_id':{'$ref':'source.id'},'operations':[{'op':'select','fields':['feature','target','label_end']}]},
            {'id':'fit','operation':'model','method':'factor','params':{},'research_selection':{
                'dataset_id':{'$ref':'table.dataset.id'},'feature_fields':['feature'],'target_field':'target','label_end_field':'label_end','as_of':clock(20)}}]}

    def execute(self, spec=None):
        with patch.object(self.service,'fetch',side_effect=self.fetch):
            return workflows.run(self.service,self.basic_spec() if spec is None else spec)

    def reseal(self, receipt):
        receipt['receipt_hash']=digest({k:v for k,v in receipt.items() if k!='receipt_hash'})
        with self.service.store.connect() as db:
            db.execute('UPDATE workflows SET receipt=? WHERE id=?',(json.dumps(receipt),receipt['id']))

    def test_real_native_chain_reopens_and_reproduces_without_fetch(self):
        receipt=self.execute()
        self.assertEqual(receipt['status'],'completed',receipt)
        self.assertEqual([s['output']['kind'] for s in receipt['steps']],['dataset','preparation','experiment'])
        self.assertEqual(receipt['steps'][1]['request']['dataset_id'],receipt['steps'][0]['output']['dataset_id'])
        reopened=Service(self.home)
        with patch.object(reopened,'fetch',side_effect=AssertionError('reproduction must not fetch')):
            replay=workflows.reproduce(reopened,receipt['id'])
        self.assertTrue(replay['matches'],replay)
        self.assertEqual(replay['provider_requests'],0)
        self.assertEqual(replay['publisher_reruns'],0)
        self.assertTrue(all(s['matches'] for s in replay['steps']))

    def test_forward_references_unknown_operations_and_secret_params_preflight(self):
        invalid=[{'steps':[{'id':'a','operation':'fetch','source_id':'fixture','params':{'x':{'$ref':'later.id'}}},{'id':'later','operation':'model','method':'pricing'}]},
                 {'steps':[{'id':'a','operation':'shell','code':'unsafe'}]},
                 {'steps':[{'id':'a','operation':'fetch','source_id':'fixture','params':{'headers':{'Authorization':'no'}}}]},
                 {'steps':[{'id':'a','operation':'fetch','source_id':'fixture','params':{'nested':{'api_key':'not allowed'}}}]}]
        with patch.object(self.service,'fetch') as fetch:
            for spec in invalid:
                with self.subTest(spec=spec),self.assertRaises(ValueError):
                    workflows.run(self.service,spec)
            fetch.assert_not_called()
        self.assertEqual(self.service.store.workflows(),[])

    def test_invalid_reference_path_retains_first_output_and_stops(self):
        spec=self.basic_spec();spec['steps'][1]['dataset_id']={'$ref':'source.missing'}
        receipt=self.execute(spec)
        self.assertEqual(receipt['status'],'failed')
        self.assertEqual(len(receipt['steps']),2)
        self.assertEqual(receipt['failure']['step_id'],'table')
        self.assertIn('output',receipt['steps'][0])
        self.assertNotIn('output',receipt['steps'][1])
        self.assertEqual(len(self.service.store.experiments()),0)

    def test_fetch_failure_never_persists_secret_bearing_provider_error(self):
        with patch.object(self.service,'fetch',side_effect=ValueError('https://provider/?api_key=never-persist-this')):
            receipt=workflows.run(self.service,self.basic_spec())
        self.assertEqual(receipt['status'],'failed')
        self.assertNotIn('never-persist-this',json.dumps(receipt))
        self.assertEqual(len(receipt['steps']),1)

    def test_numeric_rejection_blocks_downstream_even_if_nested(self):
        original=self.service.run
        def rejected(body):
            result=original(body)
            result['result']['diagnostics']={'solver_converged':False}
            result['id']='f'*32
            result.pop('receipt_hash',None)
            return self.service.store.save_experiment(result)
        with patch.object(self.service,'run',side_effect=rejected) as run:
            receipt=workflows.run(self.service,{'steps':[{'id':'one','operation':'model','method':'pricing','params':{}},
                                                       {'id':'never','operation':'model','method':'pricing','params':{}}]})
        self.assertEqual(run.call_count,1)
        self.assertEqual(receipt['status'],'failed')
        self.assertIn('diagnostics.solver_converged',receipt['failure']['error'])
        self.assertIn('experiment_id',receipt['steps'][0]['output'])
        self.assertFalse(workflows.reproduce(self.service,receipt['id'])['matches'])

    def test_failed_script_receipt_is_retained_and_publish_never_runs(self):
        mocked={'receipt':{'status':'timeout','stdout':'','stderr':'','metrics':{}},'artifacts':[]}
        mocked['receipt']['receipt_hash']=digest(mocked['receipt'])
        with patch('quantlab.research_runtime.run_script',return_value=mocked),patch.object(self.service,'publish_research_artifact') as publish:
            receipt=workflows.run(self.service,{'steps':[{'id':'code','operation':'script','code':'while True: pass'},
                {'id':'never','operation':'publish','script_id':{'$ref':'code.id'},'artifact_id':'a'*32}]})
        self.assertEqual(receipt['status'],'failed')
        self.assertEqual(receipt['steps'][0]['output']['status'],'timeout')
        publish.assert_not_called()

    def test_resolved_request_tampering_and_step_identity_rejected(self):
        for mutation in ('request','output','step'):
            receipt=self.execute()
            if mutation=='request':receipt['steps'][1]['request']['name']='changed'
            elif mutation=='output':receipt['steps'][0]['output']['raw_hash']='0'*64
            else:receipt['steps'][0]['operation']='publish'
            self.reseal(receipt)
            with self.subTest(mutation=mutation),self.assertRaises(RuntimeError):
                workflows.reproduce(self.service,receipt['id'])

    def test_frozen_source_blob_tampering_rejected(self):
        receipt=self.execute()
        path=self.service.store.home/'blobs'/(receipt['steps'][0]['output']['raw_hash']+'.json')
        path.write_text('{}')
        with self.assertRaisesRegex(RuntimeError,'integrity'):
            workflows.reproduce(self.service,receipt['id'])

    def test_frozen_source_metadata_identity_cannot_be_resealed_in_place(self):
        receipt=self.execute()
        identifier=receipt['steps'][0]['output']['dataset_id']
        metadata=self.service.store.dataset(identifier)['dataset'];metadata['provenance']['module_hashes']['fixture']='2'*64
        with self.service.store.connect() as db:
            db.execute('UPDATE datasets SET metadata=? WHERE id=?',(json.dumps(metadata),identifier))
        with self.assertRaisesRegex(RuntimeError,'identity changed'):
            workflows.reproduce(self.service,receipt['id'])

    def test_mismatched_actual_model_reproduction_stops_honestly(self):
        receipt=self.execute()
        with patch.object(self.service,'reproduce',return_value={'matches':False,'result_matches':False}):
            replay=workflows.reproduce(self.service,receipt['id'])
        self.assertFalse(replay['matches'])
        self.assertFalse(replay['steps'][-1]['matches'])

    def test_bounds_duplicate_ids_and_malformed_references(self):
        for spec in ({'steps':[]},{'steps':[{'id':'a','operation':'model','method':'pricing'}]*21},
                     {'steps':[{'id':'a','operation':'model','method':'pricing'},{'id':'a','operation':'model','method':'pricing'}]},
                     {'steps':[{'id':'a','operation':'model','method':'pricing','params':{'bad':{'$ref':'a.id','extra':1}}}]},
                     {'steps':[{'id':'a','operation':'model','method':'pricing','params':{'value':float('nan')}}]}):
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                workflows.run(self.service,spec)

    def test_native_only_step_can_default_to_model_in_generalized_spec(self):
        receipt=self.execute({'steps':[{'id':'one','method':'pricing','params':{}}]})
        self.assertEqual(receipt['steps'][0]['operation'],'model')
        self.assertTrue(workflows.reproduce(self.service,receipt['id'])['matches'])

    def test_builtin_document_and_text_chain_preserves_evidence_without_custom_code(self):
        parent=self.service.import_research_file(b'Acme revenue rose 12 percent to USD 3 million.','earnings.txt')
        spec={'steps':[
            {'id':'document','operation':'document','dataset_id':parent['id']},
            {'id':'text','operation':'text_features','action':'preview','dataset_ids':[{'$ref':'document.dataset.id'}],
             'text_fields':['text'],'terms':['revenue'],'company_aliases':{'ACME':['Acme']}},
            {'id':'counts','operation':'prepare','dataset_id':{'$ref':'text.dataset.id'},
             'operations':[{'op':'select','fields':['word_count','term_0_count']}]}]}
        with patch.object(self.service,'fetch',side_effect=AssertionError('no provider fetch')),patch.object(self.service,'run_research_script',side_effect=AssertionError('no user code')):
            receipt=workflows.run(self.service,spec)
        self.assertEqual(receipt['status'],'completed',receipt)
        self.assertEqual([step['output']['kind'] for step in receipt['steps']],['document_extraction','text_preview','preparation'])
        rows=self.service.store.dataset(receipt['steps'][-1]['dataset_id'])['records']
        self.assertEqual(rows[0]['term_0_count'],1)
        self.assertIsNone(rows[0]['available_at'])
        project=self.service.projects({'name':'Text evidence','hypothesis':'Revenue language can be counted',
            'artifacts':[{'kind':'workflow','id':receipt['id']}]})
        reopened=self.service.project(project['project_id'])
        identifiers={node['id'] for node in reopened['artifact_graph']}
        self.assertIn(parent['id'],identifiers)
        self.assertIn(receipt['steps'][0]['dataset_id'],identifiers)
        with patch.object(self.service,'fetch',side_effect=AssertionError('no provider fetch')):
            replay=workflows.reproduce(self.service,receipt['id'])
        self.assertTrue(replay['matches'],replay)

    def test_reviewed_text_publication_binds_exact_existing_preview(self):
        parent=self.service.import_research_file(b'Acme revenue was USD 3 million.','earnings.txt')
        preview=self.service.text_features({'action':'preview','dataset_ids':[parent['id']],'company_aliases':{'ACME':['Acme']}})
        review={'id':'numbers','operation':'text_features','action':'publish','preview_id':preview['preview_id'],
                'preview_hash':preview['preview_hash'],'numbers':[{'candidate_id':preview['candidates'][0]['id'],
                'feature_name':'revenue','unit':'USD','entity_id':'ACME'}]}
        receipt=workflows.run(self.service,{'steps':[review]})
        self.assertEqual(receipt['status'],'completed',receipt)
        self.assertEqual(receipt['steps'][0]['output']['kind'],'text_publication')
        self.assertEqual(self.service.store.dataset(receipt['steps'][0]['dataset_id'])['records'][0]['value'],3000000)
        with patch.object(self.service,'text_features',side_effect=AssertionError('reviewed publication is frozen')):
            self.assertTrue(workflows.reproduce(self.service,receipt['id'])['matches'])
        dynamic={**review,'preview_id':{'$ref':'preview.preview_id'},'preview_hash':{'$ref':'preview.preview_hash'}}
        with self.assertRaisesRegex(ValueError,'already reviewed'):
            workflows.run(self.service,{'steps':[{'id':'preview','operation':'text_features','dataset_ids':[parent['id']]},dynamic]})

    def test_saved_dataset_to_chart_is_frozen_and_linked_without_network(self):
        parent=self.fetch({})
        spec={'steps':[
            {'id':'saved','operation':'dataset','dataset_id':parent['id']},
            {'id':'chart','operation':'plot','spec':{'schema':'quantlab2.plot.v1','dataset_id':{'$ref':'saved.id'},
             'records_hash':{'$ref':'saved.records_hash'},'collection':'records','collection_path':[],
             'type':'scatter','mappings':{'x':['feature'],'y':['target']},'options':{'limit':100}}}]}
        with patch.object(self.service,'fetch',side_effect=AssertionError('saved data must not refetch')):
            receipt=workflows.run(self.service,spec)
        self.assertEqual(receipt['status'],'completed',receipt)
        plot_id=receipt['steps'][-1]['output']['plot_id']
        self.assertEqual(self.service.plot(plot_id)['dataset_id'],parent['id'])
        project=self.service.projects({'name':'Chart evidence','artifacts':[{'kind':'workflow','id':receipt['id']}]})
        self.assertIn(plot_id,{node['id'] for node in project['artifact_graph']})
        with patch.object(self.service,'fetch',side_effect=AssertionError('no network')),patch.object(self.service,'plots',side_effect=AssertionError('no chart replacement')):
            self.assertTrue(workflows.reproduce(self.service,receipt['id'])['matches'])


@unittest.skipUnless(os.environ.get('QUANTLAB_RESEARCH_LIVE_HOME'),'explicitly built Docker runtime required')
class RealConnectedWorkflowTests(unittest.TestCase):
    fetch=WorkflowTests.fetch
    basic_spec=WorkflowTests.basic_spec
    execute=WorkflowTests.execute

    def setUp(self):
        WorkflowTests.setUp(self)
        source=Path(os.environ['QUANTLAB_RESEARCH_LIVE_HOME'])/'research-runtime/image-receipt.json'
        destination=self.home/'research-runtime/image-receipt.json'
        destination.parent.mkdir()
        shutil.copyfile(source,destination)

    def test_real_fetch_prepare_python_publish_native_reopen_reproduce(self):
        spec=self.basic_spec()
        code="""import json
from pathlib import Path
m=json.loads(Path('/data/manifest.json').read_text())
rows=json.loads(Path(m['datasets'][0]['records_path']).read_text())
for row in rows:row['feature']=row['feature']*2
Path('/outputs/features.json').write_text(json.dumps(rows,sort_keys=True,separators=(',',':')))
Path('/outputs/manifest.json').write_text(json.dumps({'artifacts':[{'name':'features.json','kind':'feature_table'}],'metrics':{'row_count':len(rows)}}))
"""
        spec['steps'][2:2]=[
            {'id':'code','operation':'script','code':code,'dataset_ids':[{'$ref':'table.dataset.id'}]},
            {'id':'features','operation':'publish','script_id':{'$ref':'code.id'},'artifact_id':{'$ref':'code.artifacts.0.id'},'availability_policy':'user_asserted'}]
        spec['steps'][-1]['research_selection']['dataset_id']={'$ref':'features.id'}
        receipt=self.execute(spec)
        self.assertEqual(receipt['status'],'completed',receipt)
        self.assertEqual([s['operation'] for s in receipt['steps']],['fetch','prepare','script','publish','model'])
        script_id=receipt['steps'][2]['script_id']
        self.assertEqual(self.service.research_script(script_id)['code'],code)
        published=receipt['steps'][3]['output']
        self.assertEqual(published['script_id'],script_id)
        self.assertEqual(published['availability_policy'],'user_asserted')
        with (patch('quantlab.connectors.fetch',side_effect=AssertionError('No provider requests during reproduction')),
             patch.object(self.service,'fetch',side_effect=AssertionError('No workflow fetch rerun')),
             patch.object(self.service,'publish_research_artifact',side_effect=AssertionError('No publisher rerun'))):
            replay=workflows.reproduce(self.service,receipt['id'])
        self.assertTrue(replay['matches'],replay)
        self.assertEqual(len(replay['steps']),5)
        self.assertTrue(replay['steps'][2]['reproduction']['outputs_match'])

    def test_real_sql_csv_typed_publish_to_native(self):
        spec=self.basic_spec()
        spec['steps'][2:2]=[
            {'id':'code','operation':'script','language':'sql','code':'SELECT feature,target,event_time,available_at,label_end FROM dataset_1 ORDER BY feature','dataset_ids':[{'$ref':'table.dataset.id'}]},
            {'id':'features','operation':'publish','script_id':{'$ref':'code.id'},'artifact_id':{'$ref':'code.artifacts.0.id'},'availability_policy':'user_asserted','column_types':{'feature':'number','target':'number'}}]
        spec['steps'][-1]['research_selection']['dataset_id']={'$ref':'features.id'}
        receipt=self.execute(spec)
        self.assertEqual(receipt['status'],'completed',receipt)
        rows=self.service.store.dataset(receipt['steps'][3]['dataset_id'])['records']
        self.assertIsInstance(rows[0]['feature'],float)
        self.assertTrue(workflows.reproduce(self.service,receipt['id'])['matches'])


if __name__=='__main__':
    unittest.main()
