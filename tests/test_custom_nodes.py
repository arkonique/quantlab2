"""Static discovery safety and actual isolated custom-function execution."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from quantlab import custom_nodes as nodes
from quantlab.service import Service


PYTHON = '''def add(a: float, b: float = 2.0) -> float:
    """Add two numeric inputs."""
    return a + b
'''
CPP = 'double multiply(double x, double y=2.0) { return x*y; }\n'
CPP_JSON = '''// quantlab-node: {"function":"table","abi":"json","parameters":[{"name":"data","type":"dataset"}],"outputs":[{"name":"rows","type":"array","items":{"type":"object"}},{"name":"count","type":"integer"}]}
nlohmann::json table(const nlohmann::json& inputs) {
    nlohmann::json rows=nlohmann::json::array();
    for(const auto& row:inputs.at("data").at("records")) rows.push_back({{"x",row.at("x").get<int>()*2}});
    return {{"rows",rows},{"count",rows.size()}};
}
'''


def definition(filename='functions.py', code=PYTHON):
    found,errors=nodes.discover(filename,code)
    if errors:
        raise AssertionError(errors)
    return found[0]


class CustomDiscoveryTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='quantlab-custom-discovery-')
        self.addCleanup(temporary.cleanup)
        self.home=Path(temporary.name)
        self.service=Service(self.home)

    def test_catalog_missing_folder_is_readonly_and_never_runs_code(self):
        # The app may create the empty convenience folder at startup. Discovery
        # itself must not recreate it or execute source.
        directory=self.home/'custom_nodes'
        if directory.exists():directory.rmdir()
        result=nodes.catalog(self.service)
        self.assertEqual(result['nodes'],[])
        self.assertFalse((self.home/'custom_nodes').exists())
        code="raise RuntimeError('must not execute at discovery')\n"+PYTHON
        with patch.object(self.service,'run_research_script',side_effect=AssertionError('No execution')):
            imported=nodes.import_source(self.service,{'filename':'side_effect.py','code':code})
            self.assertEqual(len(imported['imported']),1)
            self.assertEqual(len(nodes.catalog(self.service)['nodes']),1)

    def test_python_signature_defaults_tuple_metadata_and_unannotated_json(self):
        code='''# quantlab-node: {"function":"summary","name":"Summary","output_names":["count","total"]}
def summary(values: list[float], scale: float = 1.0, *, label: str | None = None) -> tuple[int, float]:
    return len(values), sum(values)*scale
def identity(value):
    return value
'''
        found,errors=nodes.discover('stats.py',code)
        self.assertFalse(errors)
        self.assertEqual([o['name'] for o in found[0]['outputs']],['count','total'])
        self.assertEqual(found[0]['parameters'][0]['schema'],{'type':'array','items':{'type':'number'}})
        self.assertEqual(found[0]['parameters'][2]['default'],None)
        self.assertTrue(found[0]['parameters'][2]['schema']['nullable'])
        self.assertEqual(found[1]['parameters'][0]['type'],'json')
        self.assertEqual(found[0]['source_sha256'],hashlib.sha256(code.encode()).hexdigest())

    def test_annotation_and_default_expressions_are_never_evaluated(self):
        for code in ("def f(x: __import__('os').system('never')): return x\n",
                     "def f(x=__import__('os').system('never')): return x\n"):
            found,errors=nodes.discover('malicious.py',code)
            self.assertEqual(found,[])
            self.assertTrue(errors)

    def test_unsupported_async_variadic_decorated_and_classes_are_diagnostic(self):
        for code in ('async def f(x): return x\n','def f(*args): return args\n',
                     '@decorate\ndef f(x): return x\n','class Tools:\n def method(self): return 1\n'):
            found,errors=nodes.discover('unsupported.py',code)
            self.assertFalse(found)
            self.assertTrue(errors)

    def test_duplicate_python_names_and_reserved_paths_are_rejected(self):
        found,errors=nodes.discover('duplicate.py',PYTHON+PYTHON.replace('2.0','3.0'))
        self.assertFalse(found)
        self.assertTrue(all('Duplicate' in error['message'] for error in errors))
        for name in ('__proto__','prototype','constructor'):
            found,errors=nodes.discover('reserved.py',f'def {name}(x): return x\n')
            self.assertFalse(found)
            self.assertTrue(errors)

    def test_nested_dataset_annotations_are_clearly_unsupported(self):
        for annotation in ('list[Dataset]','dict[str, Dataset]','tuple[Dataset, int]'):
            found,errors=nodes.discover('nested.py',f'def f(data: {annotation}) -> int: return 1\n')
            self.assertFalse(found)
            self.assertIn('direct function argument',errors[0]['message'])

    def test_pinned_definition_detects_code_signature_and_display_tampering(self):
        pinned=definition()
        self.assertEqual(nodes.validate_definition(pinned),pinned)
        for key,value in (('code',PYTHON+'#changed\n'),('name','Forged title'),('signature_sha256','0'*64),('extra',True)):
            changed=deepcopy(pinned);changed[key]=value
            with self.assertRaises(ValueError):nodes.validate_definition(changed)

    def test_import_is_explicit_noclobber_and_old_definition_survives_replacement(self):
        first=nodes.import_source(self.service,{'filename':'stats.py','code':PYTHON})
        old=first['nodes'][0]['definition']
        with self.assertRaisesRegex(ValueError,'explicitly choose replace'):
            nodes.import_source(self.service,{'filename':'stats.py','code':PYTHON.replace('2.0','3.0')})
        same=nodes.import_source(self.service,{'filename':'stats.py','code':PYTHON})
        self.assertEqual(first['imported'],same['imported'])
        newer=nodes.import_source(self.service,{'filename':'stats.py','code':PYTHON.replace('2.0','3.0'),'replace':True})
        self.assertNotEqual(newer['imported'],first['imported'])
        self.assertEqual(nodes.validate_definition(old),old)

    def test_unsafe_names_and_invalid_sources_never_create_import_files(self):
        for filename in ('../secret.py','x\\evil.py','C:source.py','CON.py','file.py.','file.txt'):
            with self.assertRaises(ValueError):nodes.import_source(self.service,{'filename':filename,'code':PYTHON})
        bad=nodes.import_source(self.service,{'filename':'bad.py','code':'def invalid('})
        self.assertEqual(bad['imported'],[])
        self.assertTrue(bad['import_errors'])
        self.assertFalse((self.home/'custom_nodes/bad.py').exists())

    def test_symlink_sources_and_folder_are_not_followed(self):
        directory=self.home/'custom_nodes';directory.mkdir(exist_ok=True)
        outside=self.home/'outside.py';outside.write_text(PYTHON)
        link=directory/'linked.py'
        try:link.symlink_to(outside)
        except OSError as error:self.skipTest('Symlink creation unavailable: '+type(error).__name__)
        result=nodes.catalog(self.service)
        self.assertFalse(result['nodes']);self.assertTrue(result['errors'])
        with self.assertRaisesRegex(ValueError,'links'):
            nodes.import_source(self.service,{'filename':'other.py','code':PYTHON})
        link.unlink();directory.rmdir();directory.symlink_to(self.home/'absent',target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'link'):nodes.catalog(self.service)

    def test_import_caps_apply_before_any_extra_file_write(self):
        nodes.import_source(self.service,{'filename':'one.py','code':PYTHON})
        with patch.object(nodes,'MAX_FILES',1),self.assertRaisesRegex(ValueError,'exceed'):
            nodes.import_source(self.service,{'filename':'two.py','code':PYTHON})
        self.assertFalse((self.home/'custom_nodes/two.py').exists())
        with patch.object(nodes,'MAX_TOTAL_BYTES',1),self.assertRaisesRegex(ValueError,'exceed'):
            nodes.import_source(self.service,{'filename':'two.py','code':PYTHON})
        with patch.object(nodes,'MAX_NODES',1),self.assertRaisesRegex(ValueError,'128 discovered'):
            nodes.import_source(self.service,{'filename':'two.py','code':PYTHON})
        self.assertFalse((self.home/'custom_nodes/two.py').exists())

    def test_bom_source_hash_is_exact_and_scanner_matches_import(self):
        code='\ufeff'+PYTHON
        result=nodes.import_source(self.service,{'filename':'bom.py','code':code})
        pinned=result['nodes'][0]['definition']
        self.assertEqual(pinned['source_sha256'],hashlib.sha256(code.encode()).hexdigest())
        self.assertEqual((self.home/'custom_nodes/bom.py').read_bytes(),code.encode())
        self.assertEqual(nodes.catalog(self.service)['nodes'][0]['definition'],pinned)

    def test_cpp_scalar_vector_string_default_and_metadata_schemas(self):
        code='std::string greet(std::string label="hello") { return label; }\ndouble sum(const std::vector<double>& xs) { return 0; }'
        found,errors=nodes.discover('tools.cpp',code)
        self.assertFalse(errors)
        self.assertEqual(found[0]['parameters'][0]['default'],'hello')
        self.assertEqual(found[1]['parameters'][0]['schema'],{'type':'array','items':{'type':'number'}})
        meta=definition('table.cpp',CPP_JSON)
        self.assertEqual(meta['parameters'][0]['type'],'dataset')
        self.assertEqual([output['name'] for output in meta['outputs']],['rows','count'])

    def test_cpp_comments_strings_methods_and_overloads_are_not_fake_nodes(self):
        found,errors=nodes.discover('fake.cpp','const char* example="double fake(double x) {return x;}";\nclass T { double method(double x) { return x; } };')
        self.assertFalse(found);self.assertTrue(errors)
        found,errors=nodes.discover('overload.cpp','double f(double x){return x;} int f(int x){return x;}')
        self.assertFalse(found);self.assertTrue(errors)

    def test_strict_input_types_defaults_nan_and_unknown_args(self):
        pinned=definition()
        self.assertEqual(nodes.validate_request({'definition':pinned,'inputs':{'a':1.}})['inputs'],{'a':1.,'b':2.})
        for inputs in ({},{'a':True},{'a':float('nan')},{'a':1.,'unknown':2},{'a':'1'}):
            with self.assertRaises(ValueError):nodes.validate_request({'definition':pinned,'inputs':inputs})
        nodes.validate_request({'definition':pinned,'inputs':{'a':None}},allow_incomplete=True)

    def test_cpp_narrowing_never_wraps_ints_vectors_or_overflows_float32(self):
        for type_name,valid,invalid in [('int',2**31-1,2**31),('long long',2**63-1,2**63),
                                       ('std::vector<int>',[1,2],[1,2**31]),('float',1.,1e40)]:
            pinned=definition('bounds.cpp',f'{type_name} f({type_name} x) {{ return x; }}')
            nodes.validate_request({'definition':pinned,'inputs':{'x':valid}})
            with self.assertRaises(ValueError):nodes.validate_request({'definition':pinned,'inputs':{'x':invalid}})
        pinned=definition('bounds.cpp','int f(int x){return x;}')
        with self.assertRaises(ValueError):nodes.validate_request({'definition':pinned,'inputs':{'x':True}})

    def test_dataset_selection_one_wire_static_refs_and_no_runtime_fallback(self):
        pinned=definition('dataset.py','def count(data: Dataset) -> int:\n return len(data["records"])\n')
        identifier='a'*32
        request=nodes.validate_request({'definition':pinned,'inputs':{'data':identifier}})
        self.assertEqual(request['dataset_ids'],[identifier])
        ref={'$ref':'source.dataset_id'}
        nodes.validate_request({'definition':pinned,'inputs':{'data':ref},'dataset_ids':[ref],
            'asset_selections':[{'dataset_id':ref}]},allow_refs=True)
        with self.assertRaises(ValueError):nodes.validate_request({'definition':pinned,'inputs':{'data':ref}})
        with patch.object(self.service,'run_research_script',return_value={'status':'infrastructure_error','id':'b'*32}) as runtime:
            with self.assertRaisesRegex(RuntimeError,'retained script '+('b'*32)):
                nodes.execute(self.service,{'definition':definition(),'inputs':{'a':1.}})
            self.assertEqual(runtime.call_count,1)
            self.assertIn('custom_node_definition',runtime.call_args.args[0]['inputs'])


@unittest.skipUnless(os.environ.get('QUANTLAB_CUSTOM_NODES_LIVE_HOME'),'Explicit existing research image required')
class RealCustomFunctionTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='quantlab-custom-functions-live-')
        self.addCleanup(temporary.cleanup);self.home=Path(temporary.name)
        target=self.home/'research-runtime/image-receipt.json';target.parent.mkdir()
        shutil.copyfile(Path(os.environ['QUANTLAB_CUSTOM_NODES_LIVE_HOME'])/'research-runtime/image-receipt.json',target)
        self.service=Service(self.home)

    def test_actual_python_dataset_tuple_and_saved_source_replay_after_file_change(self):
        code='''# quantlab-node: {"function":"summary","output_names":["count","selected"]}
def summary(data: Dataset) -> tuple[int,int]:
    return len(data['records']),len(QUANTLAB_CONTEXT['datasets'])
'''
        imported=nodes.import_source(self.service,{'filename':'summary.py','code':code})
        pinned=imported['nodes'][0]['definition']
        selected=self.service.store.save_dataset({'source_id':'test_fixture','simulated':True,'records':[{'x':1},{'x':2},{'x':3}],'raw':{'selected':True}})
        self.service.store.save_dataset({'source_id':'test_fixture','simulated':True,'records':[{'secret':'not selected'}],'raw':{'unselected':True}})
        result=nodes.execute(self.service,{'definition':pinned,'inputs':{'data':selected['id']}})
        self.assertEqual(result['outputs'],{'count':3,'selected':1})
        receipt=self.service.research_script(result['script_id'])
        self.assertEqual(receipt['policy']['network'],'none');self.assertFalse(receipt['policy']['host_fallback'])
        self.assertEqual(receipt['dataset_ids'],[selected['id']])
        nodes.import_source(self.service,{'filename':'summary.py','code':code.replace("len(data['records'])","99"),'replace':True})
        self.assertEqual(nodes.get_result(self.service.store,result['script_id'])['outputs'],result['outputs'])
        self.assertTrue(self.service.reproduce_research_script(result['script_id'])['matches'])
        self.assertEqual(Service(self.home).research_script(result['script_id'])['script_sha256'],receipt['script_sha256'])

    def test_actual_cpp_vector_bom_and_json_dataset_output_publish(self):
        pinned=definition('sum.cpp','\ufeffdouble total(const std::vector<double>& values) {double result=0;for(double x:values)result+=x;return result;}')
        result=nodes.execute(self.service,{'definition':pinned,'inputs':{'values':[1.,2.,3.]}})
        self.assertEqual(result['outputs'],{'result':6.})
        data=self.service.store.save_dataset({'source_id':'test_fixture','simulated':True,'records':[{'x':2},{'x':4}],'raw':{'fixture':True}})
        result=nodes.execute(self.service,{'definition':definition('table.cpp',CPP_JSON),'inputs':{'data':data['id']}})
        self.assertEqual(result['outputs'],{'rows':[{'x':4},{'x':8}],'count':2})
        published=self.service.publish_research_artifact({'script_id':result['script_id'],'artifact_id':result['artifact_id'],
                                                         'availability_policy':'unknown','name':'Custom real runtime output'})
        rows=self.service.store.dataset(published['id'])['records']
        self.assertEqual([row['x'] for row in rows],[4,8]);self.assertTrue(all(row['available_at'] is None for row in rows))

    def test_wrong_return_type_and_artifact_tamper_never_expose_valid_outputs(self):
        with self.assertRaisesRegex(ValueError,'Output'):
            nodes.execute(self.service,{'definition':definition('bad.py','def bad() -> int:\n return "wrong"\n'),'inputs':{}})
        result=nodes.execute(self.service,{'definition':definition(),'inputs':{'a':1.}})
        script=self.service.research_script(result['script_id'])
        artifact=next(item for item in script['artifacts'] if item['id']==result['result_artifact_id'])
        blob=self.home/'blobs'/(artifact['blob_hash']+'.json')
        blob.write_text('{}')
        with self.assertRaises(RuntimeError):nodes.get_result(self.service.store,result['script_id'])


if __name__=='__main__':
    unittest.main()
