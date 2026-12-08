"""Execute the research workspace against a synthetic DOM and API fixtures.

This checks production handlers and request/state contracts. Backend/native and
container tests establish calculation/execution; real browser QA establishes
layout, GPU output and native file/download behavior.
"""
import ast
import contextlib
import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from tests.test_data_source_ui import HARNESS as SOURCE_HARNESS, ROOT, shipped_function

DOM = SOURCE_HARNESS[SOURCE_HARNESS.index('const decode='):SOURCE_HARNESS.index('const requests=')]
HARNESS = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
''' + DOM + r'''
Object.defineProperty(Element.prototype,'selected',{get(){return this._selected===true;},set(value){this._selected=!!value;const p=this.parentElement;if(value&&p?.tagName==='select'&&!Object.hasOwn(p.attributes,'multiple'))p._value=this.value;}});
Object.defineProperty(Element.prototype,'selectedOptions',{get(){const options=this.querySelectorAll('option');return Object.hasOwn(this.attributes,'multiple')?options.filter(option=>option.selected):options.filter(option=>option.value===this.value).slice(0,1);}});
Object.defineProperty(Element.prototype,'classList',{get(){const self=this;return {toggle(name,on){let words=new Set((self.attributes.class||'').split(/\s+/).filter(Boolean));if(on)words.add(name);else words.delete(name);self.attributes.class=[...words].join(' ');}};}});
const append=Element.prototype.append;Element.prototype.append=function(...nodes){append.apply(this,nodes);if(this.tagName==='select'&&!Object.hasOwn(this.attributes,'multiple')){const selected=this.children.find(option=>option.selected);if(selected)this._value=selected.value;else if(!this._value&&this.children.length)this._value=this.children[0].value;}};
Element.prototype.remove=function(){if(this.parentElement){this.parentElement.children=this.parentElement.children.filter(node=>node!==this);this.parentElement=null;}};
Element.prototype.setRangeText=function(value,start,end){this.value=this.value.slice(0,start)+value+this.value.slice(end);this.selectionStart=this.selectionEnd=start+value.length;};
document.createElement=tag=>new Element(tag);document.documentElement=new Element('html');
const requests=[],navigation=[],assets=[],downloads=[],downloadBlobs=new Map(),uploads=[],ids={dataset:'a'.repeat(32),other:'b'.repeat(32),first:'c'.repeat(32),second:'d'.repeat(32),project:'e'.repeat(32),script:'f'.repeat(32),artifact:'1'.repeat(32),plot:'2'.repeat(32),workflow:'3'.repeat(32),published:'4'.repeat(32),prepared:'5'.repeat(32),schedule:'9'.repeat(32)};
URL.createObjectURL=blob=>{const url='blob:fixture-'+downloadBlobs.size;downloadBlobs.set(url,blob);return url;};URL.revokeObjectURL=()=>{};
Element.prototype.click=function(){if(this.tagName==='a')downloads.push({filename:this.getAttribute('download'),blob:downloadBlobs.get(this.getAttribute('href'))});else return this.fire('click');};
const copy=x=>JSON.parse(JSON.stringify(x)),deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const settle=async()=>{for(let i=0;i<20;i++)await Promise.resolve();await new Promise(setImmediate);};
const datasets=[{id:ids.dataset,name:'Synthetic rows',source_id:'synthetic',count:3,records_hash:'6'.repeat(64),raw_hash:'7'.repeat(64)},{id:ids.other,name:'Other rows',source_id:'synthetic',count:3,records_hash:'8'.repeat(64),raw_hash:'9'.repeat(64)}];
const rows=Array.from({length:3},(_,i)=>({event_time:`2026-01-0${i+1}T00:00:00Z`,available_at:`2026-01-0${i+1}T00:00:00Z`,symbol:'AAA',close:100+i,volume:1000,feature:i+1,feature_available_at:`2026-01-0${i+1}T00:00:00Z`,future_return:.01*i,future_return_available_at:`2026-01-0${i+2}T00:00:00Z`,future_return_label_end:`2026-01-0${i+2}T00:00:00Z`,target_weight:.5,signal_available_at:`2026-01-0${i+1}T00:00:00Z`,nested:{value:i,available_at:`2026-01-0${i+1}T00:00:00Z`}}));
const experiments=[{id:ids.first,method:'factor',hypothesis:'Variant1',params:{fast:1},result:{r_squared:.3}},{id:ids.second,method:'factor',hypothesis:'Variant2',params:{fast:2},result:{r_squared:.6}}];
let projects=[],revisions=[],scripts=[],schedules=[],savedCode=null,runtime={ready:false,status:'not_ready',message:'Fixture runtime unavailable',policy:{max_timeout_seconds:300}},apiOverride=null,fetchOverride=null,failSave=false;
function receipt(body){const revision=revisions.length+1,content={name:body.name||'Project',hypothesis:body.hypothesis||'',notes:body.notes||'',artifacts:copy(body.artifacts||[]),entity_mappings:copy(body.entity_mappings||[])};content.entity_mappings=content.entity_mappings.map((item,i)=>({id:item.id||'map'+i,...item,recorded_at:'2026-01-01T00:00:00Z',known_from:'2026-01-01T00:00:00Z',availability_basis:item.available_at?'user_asserted_with_linked_evidence':'unknown'}));return {schema:'quantlab2.research-project.v1',project_id:ids.project,revision,current_revision:revision,created_at:'2026-01-01T00:00:00Z',...content,receipt_hash:'a'.repeat(64),artifact_graph_hash:'b'.repeat(64),artifact_graph:content.artifacts.map(ref=>({...ref,hashes:{},summary:{}})),integrity:{status:'verified'},history:[...revisions.map(r=>({revision:r.revision,created_at:r.created_at})),{revision,created_at:'2026-01-01T00:00:00Z'}]};}
function commit(body){const r=receipt(body);revisions.push(copy(r));projects=[{project_id:r.project_id,name:r.name,hypothesis:r.hypothesis,revision:r.revision,artifact_count:r.artifacts.length}];return copy(r);}
async function backend(path,body){requests.push({path,body:body===undefined?undefined:copy(body)});if(apiOverride){const result=await apiOverride(path,body);if(result!==undefined)return result;}const u=new URL(path,'http://127.0.0.1:9999'),p=u.pathname;
 if(p==='/api/projects')return body?commit(body):copy(projects);
 if(p==='/api/projects/'+ids.project+'/report'){const revision=Number(u.searchParams.get('revision'));return {filename:'report-r'+revision+'.html',manifest_filename:'report-r'+revision+'.manifest.json',media_type:'text/html',content:'<!doctype html>\r\n<h1>Saved research 🧪 · revision '+revision+'</h1>\r\n',manifest_json:'{"schema":"quantlab2.research-report.v1","revision":'+revision+',"retained_number":1.0}'};}
 if(p==='/api/projects/'+ids.project){if(body){if(failSave||body.expected_revision!==revisions.length)throw Error('Research project changed; reopen it before saving a revision');return commit(body);}const n=Number(u.searchParams.get('revision')||revisions.length);return {...copy(revisions[n-1]),current_revision:revisions.length,history:revisions.map(r=>({revision:r.revision,created_at:r.created_at}))};}
 if(p.endsWith('/compare'))return {project_id:ids.project,revision:body.revision,variants:body.experiment_ids.map((id,i)=>({experiment_id:id,method:'factor',params:{fast:i+1},metrics:[{path:['r_squared'],value:.3+i*.3}],diagnostics:[{path:['accepted'],value:true}],warnings:[],receipt_hash:'c'.repeat(64)})),differing_parameters:[['fast']]};
 if(p.endsWith('/entities'))return {mappings:copy(revisions.at(-1).entity_mappings),ambiguous_entities:[],excluded:{unknown_availability:0,not_yet_recorded:0,not_yet_available:0}};
 if(p==='/api/datasets')return copy(datasets);if(p.startsWith('/api/datasets/'))return {dataset:copy(datasets.find(d=>d.id===p.split('/').at(-1))),records:copy(rows)};
 if(p==='/api/experiments')return copy(experiments);if(p==='/api/workflows')return [{id:ids.workflow,name:'Workflow'}];if(p.startsWith('/api/workflows/'))return {id:ids.workflow,steps:[]};if(p==='/api/plots')return [{id:ids.plot,name:'Plot'}];
 if(p==='/api/research/scripts'&&body===undefined)return copy(scripts);
 if(p==='/api/research/runtime'){if(body){assert.deepEqual(copy(body),{action:'build'});runtime={ready:true,status:'ready',policy:{max_timeout_seconds:300},libraries:{pandas:'pinned'}};}return copy(runtime);}
 if(p==='/api/research/scripts/save'||p==='/api/research/scripts/run'){savedCode=copy(body);const r={id:ids.script,name:body.name||'Research code',language:body.language,status:p.endsWith('/save')?'draft':'succeeded',stdout:'rows=3\n',stderr:'',dataset_ids:body.dataset_ids,asset_selections:body.asset_selections,code:body.code,inputs:body.inputs,timeout_seconds:body.timeout_seconds,datasets:body.dataset_ids.map(id=>({id})),artifacts:p.endsWith('/save')?[]:[{id:ids.artifact,name:'features.csv',media_type:'text/csv',bytes:35,sha256:'a'.repeat(64)}]};scripts=[r];return copy(r);}
 if(p==='/api/research/scripts/reproduce')return {id:body.id,rerun_id:'6'.repeat(32),matches:true,outputs_match:true,metrics_match:true,logs_match:true};
 if(p==='/api/research/scripts/'+ids.script+'/export'){const script=scripts[0],manifest_json='{"schema":"quantlab2.research-source-export.v1","retained_number":1.0,"script_id":"'+ids.script+'"}';return {filename:'research-fixture.'+({python:'py',cpp:'cpp',sql:'sql'}[script.language]),manifest_filename:'research-fixture.manifest.json',media_type:'text/plain',content:script.code,manifest:JSON.parse(manifest_json),manifest_json};}
 if(p==='/api/research/scripts/'+ids.script)return copy(scripts[0]);
 if(p==='/api/research/schedules'){
  if(!body)return {schedules:copy(schedules.map(({config,history,...row})=>row)),limit:100};
  if(body.action==='create'){const config={...copy(body),operation:body.operation||body.source.kind,project_id:body.project_id||null,project_revision:body.project_revision||null};schedules=[{id:ids.schedule,name:body.name,operation:config.operation,state:body.enabled?'active':'paused',revision:1,interval_seconds:body.interval_seconds,start_at:body.start_at,end_at:body.end_at,next_run_at:body.enabled?body.start_at:null,config,config_hash:'8'.repeat(64),history:[],history_total:0}];return copy(schedules[0]);}
  const schedule=schedules[0];if(body.expected_revision!==schedule.revision)throw Error('Schedule revision changed');
  if(body.action==='run_now'){schedule.history.push({job_id:'7'.repeat(32),due_at:body.start_at||schedule.start_at,job_state:'queued',attempts:0,max_attempts:1});schedule.history_total++;}
  else{schedule.revision++;if(body.action==='update'){Object.assign(schedule.config,copy(body));Object.assign(schedule,{name:body.name,interval_seconds:body.interval_seconds,start_at:body.start_at,end_at:body.end_at});}else schedule.state={pause:'paused',resume:'active',cancel:'cancelled'}[body.action];}
  return copy(schedule);
 }
 if(p==='/api/research/schedules/'+ids.schedule)return copy(schedules[0]);
 if(p==='/api/research/artifacts/publish'){const d={id:ids.published,name:body.name,source_id:'research_script',count:3};datasets.push(d);return copy(d);}
 if(p==='/api/research/data/prepare'){const d={id:ids.prepared,name:body.name,source_id:'research_prepared',count:3,records_hash:'d'.repeat(64)};datasets.push(d);return {dataset:d,records:copy(rows),preparation:{id:'7'.repeat(32),operations:copy(body.operations),parent_datasets:[{id:body.dataset_id}],receipt_hash:'e'.repeat(64)}};}
 if(p==='/api/research/data/'+ids.prepared+'/reproduce')return {matches:true,dataset_id:ids.prepared};
 if(p==='/api/research/run'){const r={id:ids.first,method:body.method,params:copy(body.params),data_binding:copy(body.research_selection),result:{r_squared:.7,accepted:true}};return r;}
 if(p==='/api/signal-exports'){const manifest_json='{"schema":"quantlab2.signal-export.v1","weight":1.0}';return {filename:'signals-'+body.target+(body.target==='tradingview'?'.pine':'.py'),content:'# frozen 🧪\r\n// <script>literal</script>\r\n',manifest:JSON.parse(manifest_json),manifest_json,metadata:{recomputes_model:false,limitations:['Frozen observations only.']}};}
 throw Error('Unexpected fixture request '+path);
}
const window={QuantLabApp:{navigate:async route=>navigation.push(['route',route]),openDataset:id=>navigation.push(['dataset',id]),openPlot:id=>navigation.push(['plot',id]),showExperiment:id=>navigation.push(['experiment',id]),refreshData:async()=>{}}};
const context={window,document,console,AbortController,structuredClone,TextEncoder,Blob,URL,btoa:source=>Buffer.from(source,'binary').toString('base64'),location:{origin:'http://127.0.0.1:9999'},setTimeout,clearTimeout,fetch:async(url,options)=>{if(fetchOverride){const result=await fetchOverride(url,options);if(result!==undefined)return result;}if(url==='/api/research/files'){uploads.push({url,options});const d={id:ids.published,name:'Imported research',count:1,source_id:'research_file',provenance:{file_import:{kind:'table',parsed_rows:1}}};datasets.push(d);return {ok:true,json:async()=>copy(d)};}assert.match(url,/^\/api\/research\/artifacts\//);return {ok:true,blob:async()=>new Blob(['symbol,close\n001,12.5\n002,13.0\n'],{type:'text/csv'})};}};
Object.defineProperty(context,'localStorage',{get(){throw Error('Persistent browser storage forbidden');}});Object.defineProperty(context,'sessionStorage',{get(){throw Error('Persistent browser storage forbidden');}});
vm.createContext(context);vm.runInContext(fs.readFileSync('web/research.js','utf8'),context);const research=window.QuantLabResearch,qa=research.testing;
const methods=[{id:'factor',sample_params:{x:[1,2,3],y:[2,3,4]}},{id:'factor_model',sample_params:{factors:[[1],[2]],y:[2,3],hac_lags:1}},{id:'nested_research',sample_params:{features:[[1]],targets:[2],outer_train_size:12}},{id:'purged_cv',sample_params:{label_end:[1],n_splits:3}},{id:'execution_backtest',sample_params:{prices:[[1]],volumes:[[2]],target_weights:[[.5]],commission_bps:1}}];
function mount(){document.body.innerHTML='<main id="workspace"></main>';return research.mount(document.querySelector('#workspace'),{api:backend,datasets:copy(datasets),experiments:copy(experiments),methods});}
function value(view,id,x){view.q('#'+id).value=x;}
function multiple(control,values){control.querySelectorAll('option').forEach(option=>option.selected=values.includes(option.value));}
function byText(root,label){return root.querySelectorAll('button').find(button=>button.textContent===label);}
function field(view,id,path){const options=view.q('#'+id).querySelectorAll('option'),index=options.find(option=>option.textContent===path)?.value;assert.notEqual(index,undefined,'missing field '+id+':'+path);view.q('#'+id).value=index;return index;}
async function create(view){value(view,'rw-name','Retail question');value(view,'rw-hypothesis','Does an observed feature add information?');await view.q('#rw-name').fire('input');await view.q('#rw-save').fire('click');}
async function link(view,kind,id){value(view,'rw-link-kind',kind);await view.q('#rw-link-kind').fire('change');value(view,'rw-link-id',id);await view.q('#rw-add-link').fire('click');}
(async()=>{await eval('(async()=>{'+input.work+'})()');research.dispose();process.stdout.write(JSON.stringify({ok:true}));})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
'''


@unittest.skipUnless(shutil.which('node'), 'Node.js required')
class ResearchUITests(unittest.TestCase):
    def execute(self, work):
        result = subprocess.run([shutil.which('node'), '-e', HARNESS], input=json.dumps({'work': work}), cwd=ROOT,
                                capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def starter_templates(self):
        result = subprocess.run([shutil.which('node'), '-e', r'''
const fs=require('node:fs'),vm=require('node:vm'),window={};
vm.runInNewContext(fs.readFileSync('web/research.js','utf8'),{window,structuredClone});
process.stdout.write(JSON.stringify(window.QuantLabResearch.testing.TEMPLATES));
'''], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def run_python_starter(self, directory, rows, inputs, asset=None):
        data, output = directory / 'data', directory / 'outputs'
        data.mkdir()
        output.mkdir()
        manifest = {'datasets': [], 'assets': []}
        if rows is not None:
            records = data / 'rows.json'
            records.write_text(json.dumps(rows), encoding='utf-8')
            manifest['datasets'].append({'records_path': str(records)})
        if asset is not None:
            source = data / 'source.tiff'
            source.write_bytes(asset)
            manifest['assets'].append({'name': 'source.tiff', 'path': str(source)})
        (data / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        (data / 'input.json').write_text(json.dumps(inputs), encoding='utf-8')

        class LocalPaths(ast.NodeTransformer):
            def visit_Constant(self, node):
                if isinstance(node.value, str):
                    for prefix, folder in (('/data', data), ('/outputs', output)):
                        if node.value == prefix or node.value.startswith(prefix + '/'):
                            return ast.copy_location(ast.Constant(str(folder) + node.value[len(prefix):]), node)
                return node

        class Frame:
            def __init__(self, records):
                self.records = records

            def to_csv(self, filename, index=False):
                with open(filename, 'w', newline='', encoding='utf-8') as handle:
                    writer = csv.DictWriter(handle, list(dict.fromkeys(key for row in self.records for key in row)))
                    writer.writeheader()
                    writer.writerows(self.records)

            def select_dtypes(self, **kwargs):
                return types.SimpleNamespace(empty=True)

        # Keep real starter file I/O; plotting libraries are exercised by container QA.
        pandas = types.ModuleType('pandas')
        pandas.DataFrame = Frame
        matplotlib = types.ModuleType('matplotlib')
        matplotlib.use = lambda backend: None
        pyplot = types.ModuleType('matplotlib.pyplot')
        matplotlib.pyplot = pyplot
        tree = ast.fix_missing_locations(LocalPaths().visit(ast.parse(self.starter_templates()['python'])))
        with patch.dict(sys.modules, {'pandas': pandas, 'matplotlib': matplotlib, 'matplotlib.pyplot': pyplot}):
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(tree, 'shipped-python-starter', 'exec'), {})
        return output

    def test_python_starter_preserves_nested_dataset_metadata_as_valid_json_artifact(self):
        from quantlab.research_runtime import _artifact

        rows = [{'record_type': 'cog', 'metadata': {'bounds': [1, 2, 3, 4], 'bands': [{'name': 'height'}]}},
                {'record_type': 'cog', 'metadata': {'bounds': None}, 'optional': 'different columns'}]
        image = b'II*\x00retained-tiff-fixture'
        with tempfile.TemporaryDirectory() as temporary:
            output = self.run_python_starter(Path(temporary), rows, {}, image)
            encoded = (output / 'records.json').read_bytes()
            self.assertEqual(json.loads(encoded), {'records': rows})
            self.assertEqual((output / 'source.tiff').read_bytes(), image)
            artifact = _artifact('records.json', encoded, {})
            self.assertEqual(artifact['validation_scope'], 'finite_json')
            self.assertEqual(artifact['kind'], 'file')
            with self.assertRaisesRegex(ValueError, 'consistent scalar columns'):
                _artifact('records.json', json.dumps(rows).encode(), {})

    def test_python_starter_without_datasets_preserves_nested_inputs(self):
        from quantlab.research_runtime import _artifact

        inputs = {'selection': {'symbols': ['AAA', 'BBB']}, 'settings': {}}
        with tempfile.TemporaryDirectory() as temporary:
            output = self.run_python_starter(Path(temporary), None, inputs)
            encoded = (output / 'inputs.json').read_bytes()
            self.assertEqual(json.loads(encoded), {'records': [inputs]})
            self.assertEqual(_artifact('inputs.json', encoded, {})['validation_scope'], 'finite_json')

    def test_loaded_python_and_cpp_starters_run_with_selected_data_and_nested_inputs(self):
        self.execute(r'''
const view=mount();await settle();await view.q('#rw-runtime-build').fire('click');
for(const language of ['python','cpp']){
 value(view,'rw-language',language);await view.q('#rw-language').fire('change');
 value(view,'rw-code-inputs','{"settings":{"symbols":["AAA","BBB"]}}');
 const selected=language==='python'?[ids.dataset]:[];multiple(view.q('#rw-code-datasets'),selected);
 await view.q('#rw-code-starter').fire('click');await view.q('#rw-runtime-run').fire('click');
 const request=requests.filter(item=>item.path==='/api/research/scripts/run').at(-1);
 assert.equal(request.body.language,language);assert.equal(request.body.code,qa.TEMPLATES[language]);
 assert.deepEqual(request.body.dataset_ids,selected);assert.deepEqual(request.body.inputs,{settings:{symbols:['AAA','BBB']}});
}
''')

    def test_saved_source_and_canonical_manifest_download_exact_bytes_for_all_languages(self):
        self.execute(r'''
const view=mount();await settle();
for(const [language,extension] of [['python','py'],['cpp','cpp'],['sql','sql']]){
 const code='// saved 🧪 <script>literal</script>\r\nline two\r\n';value(view,'rw-language',language);value(view,'rw-code',code);await view.q('#rw-code-save').fire('click');view.exportCache.clear();
 value(view,'rw-code','unsaved editor changes');await view.q('#rw-code').fire('input');
 const before=requests.filter(item=>item.path.endsWith('/export')).length;
 await byText(view.q('#rw-script-result'),'Download source').fire('click');await byText(view.q('#rw-script-result'),'Download input manifest').fire('click');
 const [source,manifest]=downloads.slice(-2);assert.equal(source.filename,'research-fixture.'+extension);assert.equal(await source.blob.text(),code);assert.equal(manifest.filename,'research-fixture.manifest.json');assert.match(await manifest.blob.text(),/"retained_number":1\.0/);assert.equal(requests.filter(item=>item.path.endsWith('/export')).length,before+1);
 assert.deepEqual(Buffer.from(await source.blob.arrayBuffer()),Buffer.from(code,'utf8'));
}
''')

    def test_project_report_exports_exact_saved_and_historical_revision_bytes(self):
        self.execute(r'''
const view=mount();await settle();assert.equal(view.q('#rw-report-download').disabled,true);await create(view);assert.equal(view.q('#rw-report-download').disabled,false);await view.q('#rw-report-download').fire('click');await view.q('#rw-report-manifest').fire('click');assert.equal(requests.filter(item=>item.path.includes('/report?')).length,1);assert.equal(downloads[0].filename,'report-r1.html');assert.equal(await downloads[0].blob.text(),'<!doctype html>\r\n<h1>Saved research 🧪 · revision 1</h1>\r\n');assert.match(await downloads[1].blob.text(),/"retained_number":1\.0/);assert.equal(view.root.querySelectorAll('h1').length,1);
value(view,'rw-notes','Second saved revision');await view.q('#rw-notes').fire('input');assert.equal(view.q('#rw-report-download').disabled,true);await view.q('#rw-save').fire('click');await view.q('#rw-report-download').fire('click');assert.equal(downloads.at(-1).filename,'report-r2.html');value(view,'rw-revision','1');await view.q('#rw-revision').fire('change');assert.equal(view.historical,true);assert.equal(view.q('#rw-report-download').disabled,false);await view.q('#rw-report-download').fire('click');assert.equal(downloads.at(-1).filename,'report-r1.html');
''')

    def test_project_report_does_not_export_unsaved_edits_or_late_responses(self):
        self.execute(r'''
const view=mount();await settle();await create(view);value(view,'rw-hypothesis','Unsaved new question');await view.q('#rw-hypothesis').fire('input');await view.q('#rw-report-download').fire('click');assert.ok(!requests.some(item=>item.path.includes('/report?')));assert.equal(downloads.length,0);assert.match(view.q('#rw-status').textContent,/Save the project revision/);await view.q('#rw-save').fire('click');const held=deferred();apiOverride=async path=>path.includes('/report?')?held.promise:undefined;const loading=view.q('#rw-report-download').fire('click');await settle();research.dispose();held.resolve({filename:'old.html',content:'old',manifest_json:'{"schema":"quantlab2.research-report.v1"}'});await loading;assert.equal(downloads.length,0);
''')

    def test_source_export_errors_and_late_responses_never_download_wrong_receipt(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-code','saved code');await view.q('#rw-code-save').fire('click');
apiOverride=async path=>path.endsWith('/export')?{content:'unsafe',manifest_json:'{"schema":"wrong"}'}:undefined;
await byText(view.q('#rw-script-result'),'Download source').fire('click');assert.equal(downloads.length,0);assert.match(view.q('#rw-status').textContent,/manifest is invalid/);
const held=deferred();apiOverride=async path=>path.endsWith('/export')?held.promise:undefined;const loading=byText(view.q('#rw-script-result'),'Download source').fire('click');await settle();research.dispose();held.resolve({filename:'old.py',content:'old',manifest_json:'{"schema":"quantlab2.research-source-export.v1"}'});await loading;assert.equal(downloads.length,0);
''')

    def test_research_file_upload_preserves_raw_bytes_filename_types_and_unknown_clocks(self):
        self.execute(r'''
const view=mount();await settle();const bytes=Buffer.from('product,postcode,score\r\n<literal>,001,12.5\r\n'+('x,002,3\r\n'.repeat(1300)),'utf8'),file=new Blob([bytes]);file.name='Canadian research 🧪.csv';view.q('#rw-import-file').files=[file];await view.q('#rw-import-file').fire('change');value(view,'rw-import-name','Research 🧪');value(view,'rw-import-types','{"score":"number","postcode":"string"}');await view.q('#rw-import-save').fire('click');
assert.equal(uploads.length,1);const sent=uploads[0].options;assert.equal(sent.method,'POST');assert.equal(sent.credentials,'same-origin');assert.equal(sent.headers['Content-Type'],'application/octet-stream');assert.equal(sent.headers['X-QuantLab-Client'],'dashboard');assert.equal(decodeURIComponent(sent.headers['X-QuantLab-Filename']),file.name);assert.deepEqual(Buffer.from(await sent.body.arrayBuffer()),bytes);const metadata=JSON.parse(Buffer.from(sent.headers['X-QuantLab-File-Options'],'base64url').toString('utf8'));assert.equal(metadata.name,'Research 🧪');assert.equal(metadata.availability_policy,'unknown');assert.equal(metadata.column_types.postcode,'string');assert.equal(metadata.clock_columns,undefined);assert.equal(view.q('#rw-import-file').files.length,0);assert.match(view.q('#rw-import-result').textContent,/parsed table rows/);assert.equal(view.q('#rw-import-result').querySelector('a').textContent,'Download original');
''')

    def test_file_reviewed_clock_mapping_and_publication_are_explicit(self):
        self.execute(r'''
const view=mount();await settle();const file=new Blob(['event,release\n2026-01-01,2026-01-02T00:00:00Z\n']);file.name='study.csv';view.q('#rw-import-file').files=[file];value(view,'rw-import-policy','user_asserted');value(view,'rw-import-event','observed_day');value(view,'rw-import-available','release_time');fetchOverride=async(url,options)=>{if(url!=='/api/research/files')return;uploads.push({url,options});return {ok:true,json:async()=>({id:ids.published,count:1,name:'Table',provenance:{file_import:{kind:'table',parsed_rows:1}}})};};await view.q('#rw-import-save').fire('click');const metadata=JSON.parse(Buffer.from(uploads[0].options.headers['X-QuantLab-File-Options'],'base64url'));assert.deepEqual(metadata.clock_columns,{event_time:'observed_day',available_at:'release_time'});assert.equal(metadata.availability_policy,'user_asserted');assert.match(view.q('#rw-import-result').textContent,/1 parsed table rows/);assert.match(view.q('#rw-import-result').textContent,/user asserted, unverified/);
''')

    def test_file_limits_types_and_server_errors_preserve_selected_file_for_retry(self):
        self.execute(r'''
const view=mount();await settle();view.q('#rw-import-file').files=[{name:'large.csv',size:64*1024*1024+1}];await view.q('#rw-import-save').fire('click');assert.equal(uploads.length,0);assert.match(view.q('#rw-status').textContent,/64 MiB/);
const file=new Blob(['id,value\n001,2\n']);file.name='valid.csv';view.q('#rw-import-file').files=[file];value(view,'rw-import-types','{"value":"function"}');await view.q('#rw-import-save').fire('click');assert.equal(uploads.length,0);assert.equal(view.q('#rw-import-file').files[0],file);value(view,'rw-import-types','{}');fetchOverride=async()=>({ok:false,status:400,json:async()=>({error:'Invalid selected file'})});await view.q('#rw-import-save').fire('click');assert.equal(view.q('#rw-import-file').files[0],file);assert.match(view.q('#rw-status').textContent,/retained for retry/);assert.equal(view.q('#rw-import-save').disabled,false);await view.q('#rw-import-clear').fire('click');assert.equal(view.q('#rw-import-file').files.length,0);
''')

    def test_opaque_file_cannot_inherit_csv_types_or_publication_clock_claim(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-import-types','{"value":"number"}');value(view,'rw-import-available','release_time');value(view,'rw-import-policy','user_asserted');const file=new Blob(['PAR1retainedPAR1']);file.name='study.parquet';view.q('#rw-import-file').files=[file];await view.q('#rw-import-file').fire('change');assert.equal(view.q('#rw-import-types').disabled,true);assert.equal(view.q('#rw-import-available').disabled,true);fetchOverride=async(url,options)=>{uploads.push({url,options});return {ok:true,json:async()=>({id:ids.published,count:1,name:'Parquet',provenance:{file_import:{kind:'opaque',parsed_rows:0}}})};};await view.q('#rw-import-save').fire('click');const metadata=JSON.parse(Buffer.from(uploads[0].options.headers['X-QuantLab-File-Options'],'base64url'));assert.equal(metadata.availability_policy,'unknown');assert.equal(metadata.column_types,undefined);assert.equal(metadata.clock_columns,undefined);assert.match(view.q('#rw-import-result').textContent,/no automatic table or document parsing/);
''')

    def test_disposed_file_upload_cannot_publish_to_a_replacement_view(self):
        self.execute(r'''
const view=mount();await settle();const file=new Blob(['a,b\n1,2\n']);file.name='file.csv';view.q('#rw-import-file').files=[file];const held=deferred();fetchOverride=async()=>held.promise;const uploading=view.q('#rw-import-save').fire('click');await settle();assert.equal(view.q('#rw-import-clear').disabled,true);research.dispose();document.body.innerHTML='<p id="replacement">Another view</p>';held.resolve({ok:true,json:async()=>({id:ids.published,name:'Old upload'})});await uploading;assert.equal(document.querySelector('#rw-import-result'),null);assert.equal(document.querySelector('#replacement').textContent,'Another view');
''')

    def test_paused_schedule_enable_pause_run_once_and_update_use_revision_guards(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-code','print(1)');await view.q('#rw-code-save').fire('click');value(view,'rw-schedule-receipt',ids.script);value(view,'rw-schedule-name','Daily research');value(view,'rw-schedule-start','2026-12-08T18:00:00Z');await view.q('#rw-schedule-save').fire('click');
const created=requests.find(item=>item.body?.action==='create'&&item.path==='/api/research/schedules').body;assert.equal(created.enabled,false);assert.deepEqual(created.source,{kind:'script',id:ids.script});assert.equal(view.selectedSchedule.state,'paused');assert.equal(view.q('#rw-schedule-enabled').disabled,true);
await byText(view.q('#rw-schedule-detail'),'Enable').fire('click');assert.equal(view.selectedSchedule.state,'active');await byText(view.q('#rw-schedule-detail'),'Pause').fire('click');assert.equal(view.selectedSchedule.state,'paused');await byText(view.q('#rw-schedule-detail'),'Run once now').fire('click');assert.equal(view.selectedSchedule.state,'paused');const run=requests.find(item=>item.body?.action==='run_now').body;assert.ok(run.request_id);assert.equal(run.expected_revision,3);assert.match(view.q('#rw-schedule-detail').textContent,/queued/);
value(view,'rw-schedule-name','Reviewed daily research');value(view,'rw-schedule-unit','1');value(view,'rw-schedule-interval','61');await view.q('#rw-schedule-save').fire('click');const update=requests.find(item=>item.body?.action==='update').body;assert.equal(update.expected_revision,3);assert.equal(update.interval_seconds,61);assert.equal(update.payload,undefined);assert.equal(update.project_id,undefined);assert.equal(view.q('#rw-schedule-unit').value,'1');
''')

    def test_schedule_current_controls_build_real_prepare_signal_pipeline_and_project_binding(self):
        self.execute(r'''
const view=mount();await settle();await create(view);value(view,'rw-prep-dataset',ids.dataset);value(view,'rw-prep-json','[{"op":"filter","field":["feature"],"operator":"not_null"}]');value(view,'rw-signal-dataset',ids.dataset);await view.q('#rw-signal-dataset').fire('change');await settle();const feature=view.q('#rw-signal-feature_fields').querySelectorAll('option').find(item=>item.textContent==='feature');multiple(view.q('#rw-signal-feature_fields'),[feature.value]);value(view,'rw-signal-asof','2026-02-01T00:00:00Z');value(view,'rw-schedule-source','prepare_model');await view.q('#rw-schedule-source').fire('change');value(view,'rw-schedule-name','Prepared factor');value(view,'rw-schedule-start','2026-12-08T18:00:00Z');view.q('#rw-schedule-project').checked=true;await view.q('#rw-schedule-review').fire('click');const body=copy(qa.scheduleBody(view));assert.equal(body.operation,'pipeline');assert.equal(body.payload.steps[0].operation,'prepare');assert.equal(body.payload.steps[1].method,'factor');assert.deepEqual(body.payload.steps[1].research_selection.dataset_id,{$ref:'prepared.dataset.id'});assert.equal(body.project_id,ids.project);assert.equal(body.project_revision,1);assert.match(view.q('#rw-schedule-preview').textContent,/prepare → model/);assert.equal(body.payload.steps[1].params.x,undefined);
value(view,'rw-schedule-source','current_code');value(view,'rw-code','print(1)');value(view,'rw-code-inputs','{"nested":{"x":2}}');multiple(view.q('#rw-code-datasets'),[ids.dataset]);const code=copy(qa.scheduleBody(view));assert.equal(code.operation,'script');assert.deepEqual(code.payload.inputs,{nested:{x:2}});assert.deepEqual(code.payload.dataset_ids,[ids.dataset]);
''')

    def test_schedule_validation_conflict_and_run_retry_do_not_silently_change_configuration(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-code','print(1)');value(view,'rw-schedule-source','current_code');value(view,'rw-schedule-name','Retain draft');value(view,'rw-schedule-start','2026-12-08T18:00:00');assert.throws(()=>qa.scheduleBody(view),/timezone/);value(view,'rw-schedule-start','2026-12-08T18:00:00Z');value(view,'rw-schedule-unit','60');value(view,'rw-schedule-interval','0.5');assert.throws(()=>qa.scheduleBody(view),/whole number/);value(view,'rw-schedule-interval','1');await view.q('#rw-schedule-save').fire('click');const requestIds=[];let fail=true;apiOverride=async(path,body)=>{if(path==='/api/research/schedules'&&body?.action==='run_now'){requestIds.push(body.request_id);if(fail)throw Error('Temporary request failure');}};await byText(view.q('#rw-schedule-detail'),'Run once now').fire('click');fail=false;await byText(view.q('#rw-schedule-detail'),'Run once now').fire('click');assert.equal(requestIds[0],requestIds[1]);value(view,'rw-schedule-name','Unsaved revised name');apiOverride=async(path,body)=>{if(body?.action==='update')throw Error('Schedule revision changed');};await view.q('#rw-schedule-save').fire('click');assert.equal(view.q('#rw-schedule-name').value,'Unsaved revised name');assert.match(view.q('#rw-status').textContent,/controls are retained/);
''')

    def test_schedule_detail_request_is_ignored_after_view_disposal_and_tabs_are_keyboard_accessible(self):
        self.execute(r'''
const view=mount();await settle();let tabs=view.root.querySelectorAll('[data-research-tab]');assert.equal(tabs.length,6);await tabs[0].fire('keydown',{key:'End',preventDefault(){}});assert.equal(view.tab,'signal_export');await tabs.at(-1).fire('keydown',{key:'Home',preventDefault(){}});assert.equal(view.tab,'project');
value(view,'rw-code','print(1)');value(view,'rw-schedule-source','current_code');value(view,'rw-schedule-name','One');value(view,'rw-schedule-start','2026-12-08T18:00:00Z');await view.q('#rw-schedule-save').fire('click');const held=deferred();apiOverride=async path=>path==='/api/research/schedules/'+ids.schedule?held.promise:undefined;const opening=byText(view.q('#rw-schedule-list'),'Inspect').fire('click');await settle();research.dispose();document.body.innerHTML='<p id="replacement">Other view</p>';held.resolve(copy(schedules[0]));await opening;assert.equal(document.querySelector('#rw-schedule-detail'),null);assert.equal(document.querySelector('#replacement').textContent,'Other view');
''')

    def test_schedule_blocked_run_is_honest_and_verified_latest_result_can_join_project(self):
        self.execute(r'''
const view=mount();await settle();await create(view);value(view,'rw-code','print(1)');value(view,'rw-schedule-source','current_code');value(view,'rw-schedule-name','Research');value(view,'rw-schedule-start','2026-12-08T18:00:00Z');await view.q('#rw-schedule-save').fire('click');
apiOverride=async(path,body)=>{if(body?.action==='run_now'){schedules[0].last_job={id:'6'.repeat(32),state:'succeeded'};return {dispatched:false,dispatch_status:'skipped_overlap'};}if(path==='/api/jobs/'+'6'.repeat(32))return {id:'6'.repeat(32),state:'succeeded',action:'run',result:{id:ids.first,method:'factor'},result_integrity:'verified'};};await byText(view.q('#rw-schedule-detail'),'Run once now').fire('click');assert.match(view.q('#rw-status').textContent,/another run was not added/);await byText(view.q('#rw-schedule-detail'),'Inspect latest job').fire('click');await byText(view.q('#rw-schedule-job'),'Add result to project').fire('click');assert.equal(view.draft.artifacts.at(-1).kind,'experiment');assert.equal(view.draft.artifacts.at(-1).id,ids.first);
''')

    def test_signal_exports_map_top_level_fields_and_download_exact_bytes_for_all_targets(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-signal-export-dataset',ids.dataset);await view.q('#rw-signal-export-dataset').fire('change');value(view,'rw-signal-export-instrument','NASDAQ:AAPL');
assert.ok(view.signalExport.fields.every(item=>item.path.length===1));assert.equal(view.q('#rw-signal-export-symbol').value,'');
for(const target of ['tradingview','ibkr','questrade']){
 value(view,'rw-signal-export-target',target);await view.q('#rw-signal-export-target').fire('change');await view.q('#rw-signal-export-generate').fire('click');const request=requests.filter(item=>item.path==='/api/signal-exports').at(-1);assert.equal(request.body.target,target);assert.deepEqual(request.body.fields,{effective_at:'event_time',available_at:'available_at',target_weight:'target_weight'});assert.equal(request.body.dataset_id,ids.dataset);assert.equal(request.body.symbol,'NASDAQ:AAPL');assert.equal(request.body.timeframe,'D');
 const result=view.q('#rw-signal-export-result');assert.match(result.textContent,/Frozen signal replay; model logic is not translated/);assert.equal(result.querySelectorAll('script').length,0);await byText(result,'Download script').fire('click');await byText(result,'Download manifest').fire('click');const [source,manifest]=downloads.slice(-2);assert.equal(await source.blob.text(),'# frozen 🧪\r\n// <script>literal</script>\r\n');assert.equal(await manifest.blob.text(),'{"schema":"quantlab2.signal-export.v1","weight":1.0}');assert.equal(source.filename,'signals-'+target+(target==='tradingview'?'.pine':'.py'));assert.match(manifest.filename,/\.manifest\.json$/);
}
''')

    def test_signal_export_validation_failure_and_changed_mapping_remove_stale_downloads(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-signal-export-dataset',ids.dataset);await view.q('#rw-signal-export-dataset').fire('change');value(view,'rw-signal-export-instrument','bad\ncode');await view.q('#rw-signal-export-generate').fire('click');assert.ok(!requests.some(item=>item.path==='/api/signal-exports'));value(view,'rw-signal-export-instrument','NASDAQ:AAPL');value(view,'rw-signal-export-timeframe','0');assert.throws(()=>qa.signalExportBody(view),/timeframe/);value(view,'rw-signal-export-timeframe','D');await view.q('#rw-signal-export-generate').fire('click');assert.ok(byText(view.q('#rw-signal-export-result'),'Download script'));value(view,'rw-signal-export-effective_at',view.q('#rw-signal-export-available_at').value);await view.q('#rw-signal-export-effective_at').fire('change');assert.equal(view.q('#rw-signal-export-result').children.length,0);assert.throws(()=>qa.signalExportBody(view),/distinct/);
field(view,'rw-signal-export-effective_at','event_time');apiOverride=async path=>{if(path==='/api/signal-exports')throw Error('Publication time is unknown');};await view.q('#rw-signal-export-generate').fire('click');assert.match(view.q('#rw-status').textContent,/Publication time is unknown/);assert.equal(view.q('#rw-signal-export-result').children.length,0);assert.equal(view.q('#rw-signal-export-generate').disabled,false);
''')

    def test_typing_during_signal_field_load_does_not_cancel_it_and_late_export_is_ignored(self):
        self.execute(r'''
const view=mount();await settle();const fields=deferred();apiOverride=async path=>path==='/api/datasets/'+ids.dataset?fields.promise:undefined;value(view,'rw-signal-export-dataset',ids.dataset);const loading=view.q('#rw-signal-export-dataset').fire('change');value(view,'rw-signal-export-instrument','NASDAQ:AAPL');await view.q('#rw-signal-export-instrument').fire('input');fields.resolve({dataset:copy(datasets[0]),records:copy(rows)});await loading;assert.ok(view.signalExport.fields.length);const held=deferred();apiOverride=async path=>path==='/api/signal-exports'?held.promise:undefined;const generating=view.q('#rw-signal-export-generate').fire('click');await settle();research.dispose();document.body.innerHTML='<p id="replacement">Elsewhere</p>';held.resolve({filename:'old.pine',content:'old',manifest_json:'{"schema":"quantlab2.signal-export.v1"}'});await generating;assert.equal(document.querySelector('#rw-signal-export-result'),null);assert.equal(downloads.length,0);
''')

    def test_create_link_revise_reopen_and_historical_read_only(self):
        self.execute(r'''
const view=mount();await settle();await create(view);assert.equal(view.project.revision,1);await link(view,'dataset',ids.dataset);await link(view,'experiment',ids.first);assert.equal(view.dirty,true);await view.q('#rw-save').fire('click');assert.equal(view.project.revision,2);assert.equal(view.project.artifacts.length,2);value(view,'rw-revision','1');await view.q('#rw-revision').fire('change');assert.equal(view.historical,true);assert.equal(view.q('#rw-save').disabled,true);assert.equal(view.q('#rw-name').disabled,true);await view.q('#rw-reload').fire('click');assert.equal(view.historical,false);assert.equal(view.project.revision,2);assert.equal(view.project.artifacts.length,2);
''')

    def test_concurrent_revision_error_keeps_editor_draft(self):
        self.execute(r'''
const view=mount();await settle();await create(view);value(view,'rw-notes','Keep these notes');await view.q('#rw-notes').fire('input');failSave=true;await view.q('#rw-save').fire('click');assert.equal(view.q('#rw-notes').value,'Keep these notes');assert.match(view.q('#rw-status').textContent,/draft is retained/);assert.equal(view.dirty,true);failSave=false;await view.q('#rw-save').fire('click');assert.equal(view.project.revision,2);assert.equal(view.project.notes,'Keep these notes');
''')

    def test_entity_mapping_publication_requires_evidence_and_posts_only_input_fields(self):
        self.execute(r'''
const view=mount();await settle();await create(view);for(const [id,x] of Object.entries({'rw-map-entity_id':'site:001','rw-map-issuer_id':'CIK:001','rw-map-effective_from':'2026-01-01','rw-map-available_at':'2026-01-02T00:00:00Z'}))value(view,id,x);await view.q('#rw-add-mapping').fire('click');assert.equal(view.draft.entity_mappings.length,0);assert.match(view.q('#rw-status').textContent,/linked evidence/);await link(view,'dataset',ids.dataset);multiple(view.q('#rw-mapping-evidence'),['0']);await view.q('#rw-add-mapping').fire('click');await view.q('#rw-save').fire('click');assert.equal(view.project.entity_mappings.length,1);value(view,'rw-entity-date','2026-01-02');await view.q('#rw-resolve-entities').fire('click');assert.match(view.q('#rw-entity-resolution-status').textContent,/1 selected/);value(view,'rw-notes','Revision');await view.q('#rw-notes').fire('input');await view.q('#rw-save').fire('click');const body=requests.filter(r=>r.body?.expected_revision).at(-1).body;assert.equal(body.entity_mappings[0].known_from,undefined);assert.equal(body.entity_mappings[0].availability_basis,undefined);assert.equal(body.entity_mappings[0].evidence[0].id,ids.dataset);
''')

    def test_comparison_uses_saved_revision_and_shows_parameters_and_metrics(self):
        self.execute(r'''
const view=mount();await settle();await create(view);await link(view,'experiment',ids.first);await link(view,'experiment',ids.second);await view.q('#rw-compare').fire('click');assert.match(view.q('#rw-status').textContent,/Save the project revision/);await view.q('#rw-save').fire('click');await view.q('#rw-compare').fire('click');assert.match(view.q('#rw-compare-table').textContent,/r_squared/);assert.match(view.q('#rw-compare-table').textContent,/0.6/);assert.match(view.q('#rw-compare-differences').textContent,/fast/);assert.match(view.q('#rw-compare-params').textContent,/"fast": 2/);assert.equal(requests.find(r=>r.path.endsWith('/compare')).body.revision,2);
''')

    def test_preparation_rolling_rename_companions_and_reproduction(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-prep-dataset',ids.dataset);await view.q('#rw-prep-dataset').fire('change');await settle();value(view,'rw-prep-operation','rolling');await view.q('#rw-prep-operation').fire('change');field(view,'rw-prep-field','close');value(view,'rw-prep-output','rolling');await view.q('#rw-prep-add').fire('click');assert.equal(view.prep.operations[0].lag,1);value(view,'rw-prep-operation','rename');await view.q('#rw-prep-operation').fire('change');field(view,'rw-prep-field','rolling');value(view,'rw-prep-output','lagged_mean');await view.q('#rw-prep-add').fire('click');assert.equal(view.prep.operations[1].mapping.rolling_available_at,'lagged_mean_available_at');await view.q('#rw-prep-run').fire('click');assert.ok(requests.some(r=>r.path==='/api/research/data/prepare'));assert.equal(view.prep.result.dataset.id,ids.prepared);await byText(view.q('#rw-prep-result'),'Verify reproduction').fire('click');assert.ok(requests.some(r=>r.path==='/api/research/data/'+ids.prepared+'/reproduce'));assert.match(view.q('#rw-status').textContent,/matches/);
''')

    def test_count_is_aggregate_only_and_source_clocks_cannot_be_renamed(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-prep-dataset',ids.dataset);await view.q('#rw-prep-dataset').fire('change');await settle();value(view,'rw-prep-operation','aggregate');await view.q('#rw-prep-operation').fire('change');value(view,'rw-prep-method','count');value(view,'rw-prep-operation','rolling');await view.q('#rw-prep-operation').fire('change');assert.equal(view.q('#rw-prep-method').value,'mean');assert.equal(view.q('#rw-prep-method').querySelector('option[value="count"]').disabled,true);value(view,'rw-prep-operation','rename');await view.q('#rw-prep-operation').fire('change');assert.ok(!view.q('#rw-prep-field').querySelectorAll('option').some(option=>option.textContent==='available_at'));assert.equal(view.q('#rw-prep-name').getAttribute('maxlength'),'200');
''')

    def test_durable_code_draft_needs_no_runtime_and_preserves_selected_assets(self):
        self.execute(r'''
const view=mount();await settle();assert.equal(view.q('#rw-runtime-run').disabled,true);value(view,'rw-code','print("saved")');value(view,'rw-code-inputs','{"threshold":2}');multiple(view.q('#rw-code-assets'),[ids.dataset]);await view.q('#rw-code-save').fire('click');assert.equal(savedCode.dataset_ids[0],ids.dataset);assert.equal(savedCode.asset_selections[0].dataset_id,ids.dataset);assert.equal(savedCode.inputs.threshold,2);assert.equal(view.script.status,'draft');assert.ok(!requests.some(r=>r.path==='/api/research/scripts/run'));value(view,'rw-code','changed');value(view,'rw-script-library',ids.script);await view.q('#rw-script-library').fire('change');assert.equal(view.q('#rw-code').value,'print("saved")');assert.equal(view.q('#rw-code-inputs').value,'{\n  "threshold": 2\n}');
''')

    def test_build_run_preview_publish_with_reviewed_types_and_reproduce(self):
        self.execute(r'''
const view=mount();await settle();await view.q('#rw-runtime-build').fire('click');assert.equal(view.q('#rw-runtime-run').disabled,false);value(view,'rw-code','print("run")');await view.q('#rw-runtime-run').fire('click');assert.equal(view.script.status,'succeeded');const artifact=view.q('#rw-script-result').querySelector('.research-output-artifact');await byText(artifact,'Preview').fire('click');assert.match(artifact.textContent,/001/);const policy=artifact.querySelector('select');policy.value='user_asserted';artifact.querySelector('textarea').value='{"close":"number","symbol":"string"}';await byText(artifact,'Publish dataset').fire('click');const posted=requests.find(r=>r.path==='/api/research/artifacts/publish').body;assert.equal(posted.availability_policy,'user_asserted');assert.equal(posted.column_types.close,'number');assert.match(artifact.textContent,/Published/);await byText(view.q('#rw-script-result'),'Reproduce saved run').fire('click');assert.ok(requests.some(r=>r.path==='/api/research/scripts/reproduce'));assert.match(view.q('#rw-status').textContent,/reproduce exactly/);
''')

    def test_factor_signal_request_has_explicit_clocks_and_no_observation_arrays(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-signal-dataset',ids.dataset);await view.q('#rw-signal-dataset').fire('change');await settle();const feature=view.q('#rw-signal-feature_fields').querySelectorAll('option').find(option=>option.textContent==='feature');multiple(view.q('#rw-signal-feature_fields'),[feature.value]);value(view,'rw-signal-asof','2026-02-01T00:00:00Z');await view.q('#rw-signal-run').fire('click');const request=requests.find(r=>r.path==='/api/research/run');assert.ok(request,view.q('#rw-status').textContent);assert.equal(request.body.method,'factor');assert.equal(request.body.params.x,undefined);assert.equal(request.body.params.y,undefined);assert.equal(request.body.dataset_id,undefined);assert.deepEqual(request.body.research_selection.feature_fields,[['feature']]);assert.equal(request.body.research_selection.as_of,'2026-02-01T00:00:00Z');assert.match(view.q('#rw-signal-result').textContent,/r_squared/);
''')

    def test_plain_json_and_download_paths_reject_code_or_external_urls(self):
        self.execute(r'''
assert.throws(()=>qa.finiteJSON('NaN'));assert.throws(()=>qa.finiteJSON('{"v":1e999}'),/finite/);assert.equal(qa.safeArtifactURL('https://external.example/x'),null);assert.equal(qa.safeArtifactURL('/api/research/artifacts/'+ids.script+'/'+ids.artifact+'?token=bad'),null);assert.ok(qa.safeArtifactURL('/api/research/artifacts/'+ids.script+'/'+ids.artifact));const csv=qa.csvTable('name,value\r\n"<script>literal</script>",2\r\n"quoted,cell",3\r\n');assert.equal(csv[1][0],'<script>literal</script>');const view=mount();await settle();value(view,'rw-name','<script>project</script>');await view.q('#rw-save').fire('click');assert.equal(view.q('#rw-project-title').textContent,'<script>project</script>');assert.equal(view.q('#rw-project-title').children.length,0);
''')

    def test_all_five_native_bindings_strip_template_arrays_and_select_real_methods(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-signal-dataset',ids.dataset);await view.q('#rw-signal-dataset').fire('change');await settle();for(const method of ['factor_model','nested_research','purged_cv','execution_backtest']){value(view,'rw-signal-method',method);await view.q('#rw-signal-method').fire('change');const features=view.q('#rw-signal-feature_fields');if(features){const item=features.querySelectorAll('option').find(option=>option.textContent==='feature');multiple(features,[item.value]);}value(view,'rw-signal-asof','2026-02-01T00:00:00Z');await view.q('#rw-signal-run').fire('click');const request=requests.filter(r=>r.path==='/api/research/run').at(-1);assert.equal(request.body.method,method,view.q('#rw-status').textContent);const p=request.body.params;for(const key of ['x','y','factors','features','targets','label_end','prices','volumes','target_weights'])assert.equal(p[key],undefined,key);if(method==='nested_research')assert.equal(request.body.research_selection.as_of,undefined);if(method==='purged_cv')assert.equal(request.body.research_selection.feature_fields,undefined);if(method==='execution_backtest'){assert.deepEqual(request.body.research_selection.symbols,['AAA']);assert.equal(request.body.research_selection.feature_fields,undefined);assert.deepEqual(request.body.research_selection.price_field,['close']);}}
''')

    def test_per_feature_publication_fields_do_not_force_unused_shared_clock(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-signal-dataset',ids.dataset);await view.q('#rw-signal-dataset').fire('change');await settle();const feature=view.q('#rw-signal-feature_fields').querySelectorAll('option').find(option=>option.textContent==='feature');multiple(view.q('#rw-signal-feature_fields'),[feature.value]);value(view,'rw-signal-feature_available_field','');value(view,'rw-signal-asof','2026-02-01T00:00:00Z');value(view,'rw-signal-extra','{"feature_available_fields":[["feature_available_at"]]}');await view.q('#rw-signal-run').fire('click');const request=requests.find(r=>r.path==='/api/research/run');assert.ok(request,view.q('#rw-status').textContent);assert.deepEqual(request.body.research_selection.feature_available_fields,[['feature_available_at']]);
''')

    def test_new_project_and_code_buffers_survive_route_disposal_in_memory(self):
        self.execute(r'''
let view=mount();await settle();value(view,'rw-name','Unsaved question');value(view,'rw-hypothesis','Keep hypothesis while fetching sources');await view.q('#rw-hypothesis').fire('input');value(view,'rw-code','print("buffer")');await view.q('#rw-code').fire('input');research.dispose();view=mount();await settle();assert.equal(view.q('#rw-name').value,'Unsaved question');assert.equal(view.q('#rw-hypothesis').value,'Keep hypothesis while fetching sources');assert.equal(view.q('#rw-code').value,'print("buffer")');assert.equal(view.dirty,true);assert.equal(projects.length,0);
''')

    def test_default_publication_stays_unknown_and_late_file_read_does_not_replace_code(self):
        self.execute(r'''
const view=mount();await settle();await view.q('#rw-runtime-build').fire('click');value(view,'rw-code','print(1)');await view.q('#rw-runtime-run').fire('click');const output=view.q('#rw-script-result').querySelector('.research-output-artifact');assert.equal(output.querySelector('select').value,'unknown');await byText(output,'Publish dataset').fire('click');assert.equal(requests.find(r=>r.path==='/api/research/artifacts/publish').body.availability_policy,'unknown');const held=deferred();view.q('#rw-code-file').files=[{name:'old.py',size:20,text:()=>held.promise}];const reading=view.q('#rw-code-file').fire('change');value(view,'rw-code','newer authored code');await view.q('#rw-code').fire('input');held.resolve('old file source');await reading;assert.equal(view.q('#rw-code').value,'newer authored code');assert.equal(view.q('#rw-code-file').value,'');
''')

    def test_disposed_project_request_does_not_repopulate_replacement_view(self):
        self.execute(r'''
const view=mount();await settle();value(view,'rw-name','Pending saved project');const held=deferred();apiOverride=async(path,body)=>path==='/api/projects'&&body?held.promise:undefined;const saving=view.q('#rw-save').fire('click');await settle();assert.equal(view.q('#rw-name').disabled,true);research.dispose();document.body.innerHTML='<main id="replacement">Elsewhere</main>';held.resolve(receipt({name:'Old response'}));await saving;assert.equal(document.querySelector('#replacement').textContent,'Elsewhere');assert.equal(document.querySelector('#rw-name'),null);
''')

    def test_damaged_project_summary_is_labelled_and_does_not_replace_healthy_editor(self):
        self.execute(r'''
const view=mount();await settle();await create(view);const broken='8'.repeat(32);apiOverride=async(path,body)=>{if(path==='/api/projects'&&body===undefined)return [...copy(projects),{project_id:broken,name:'Damaged evidence',integrity:{status:'failed',chain_status:'verified'},error:'Linked evidence failed verification'}];if(path==='/api/projects/'+broken)throw Error('Research artifact integrity failure');};await view.q('#rw-save').fire('click');const button=view.q('#rw-project-list').querySelectorAll('button').find(item=>item.dataset.project===broken);assert.match(button.textContent,/Integrity check failed/);await button.fire('click');assert.equal(view.project.project_id,ids.project);assert.equal(view.q('#rw-name').value,'Retail question');assert.match(view.q('#rw-status').textContent,/integrity failure/);
''')

    def test_existing_run_viewer_exposes_retained_parameters_as_inert_text(self):
        source = (ROOT / 'web/app.js').read_text(encoding='utf-8')
        names = ('$', 'escape', 'pretty', 'format', 'when', 'methodNames', 'chip', 'button')
        declarations = [next(line.strip() for line in source.splitlines()
                             if line.strip().startswith('const ' + name + ' =') or line.strip().startswith('const ' + name + '='))
                        for name in names]
        production = '\n'.join(declarations + [shipped_function(source, 'showResult'), 'globalThis.resultQA={showResult};'])
        self.execute('vm.runInContext(' + json.dumps(production) + r''',context);
document.body.innerHTML='<div id="research-result"></div>';context.resultQA.showResult({id:ids.first,method:'factor',created_at:'2026-01-01T00:00:00Z',params:{fast:17,note:'<script>literal</script>'},result:{r_squared:.5}});const result=document.querySelector('#research-result');assert.match(result.textContent,/Inputs \/ parameters/);assert.match(result.textContent,/'fast'|"fast": 17/);assert.equal(result.querySelectorAll('script').length,0);assert.match(result.textContent,/<script>literal<\/script>/);
''')


if __name__ == '__main__':
    unittest.main()
