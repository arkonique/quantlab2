"""Execute source/setup UI code with a small synthetic DOM, without a browser.

The DOM models selectors, parsed form controls, events and attachment. It does not
claim browser layout, native validation, file-picker, accessibility or TLS QA.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


def shipped_function(source, name):
    match = re.search(r"^  (?:async )?function " + re.escape(name) + r"\(", source, re.M)
    if not match:
        raise AssertionError("Missing production function: " + name)
    following = re.search(r"^  (?:(?:async )?function |(?:const|let) )", source[match.end():], re.M)
    return source[match.start():match.end() + following.start()] if following else source[match.start():]


HARNESS = r'''
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const decode=text=>String(text).replace(/&(?:amp|lt|gt|quot|#39);/g,x=>({'&amp;':'&','&lt;':'<','&gt;':'>','&quot;':'"','&#39;':"'"}[x]));
const voidTags=new Set(['input','img','br','hr','meta','link']);
class Element {
  constructor(tag){this.tagName=tag.toLowerCase();this.children=[];this.parentElement=null;this.attributes={};this.dataset={};this.events={};this._value='';this._text='';this._html='';this.disabled=false;this.required=false;this.checked=false;this.hidden=false;this.files=[];this.open=false;}
  get id(){return this.attributes.id||'';}set id(value){this.attributes.id=String(value);}
  get value(){return this._value;}set value(value){this._value=String(value);if(this.tagName==='input'&&this.type==='file'&&value==='')this.files=[];}
  setAttribute(key,value){this.attributes[key]=String(value);if(key==='id')return;if(key==='type')this.type=String(value);if(key==='value')this._value=decode(value);if(key==='required')this.required=true;if(key==='disabled')this.disabled=true;if(key==='checked')this.checked=true;if(key==='hidden')this.hidden=true;if(key==='open')this.open=true;if(key.startsWith('data-'))this.dataset[key.slice(5).replace(/-([a-z])/g,(_,letter)=>letter.toUpperCase())]=decode(value);}
  getAttribute(name){return this.attributes[name]??null;}
  append(...nodes){for(const node of nodes){node.parentElement=this;this.children.push(node);}}
  replaceChildren(...nodes){for(const child of this.children)child.parentElement=null;this.children=[];this._text='';this._html='';this.append(...nodes);}
  get isConnected(){let node=this;while(node.parentElement)node=node.parentElement;return node===document.body;}
  set textContent(value){this.replaceChildren();this._text=String(value);}
  get textContent(){return this._text+this.children.map(child=>child.textContent).join('');}
  set innerHTML(markup){
    this.replaceChildren();this._html=String(markup);const stack=[this],tokens=String(markup).matchAll(/<\/?[a-z][^>]*>|[^<]+/gi);
    for(const token of tokens){const text=token[0];if(!text.startsWith('<')){stack.at(-1)._text+=decode(text);continue;}
      const closing=/^<\//.test(text),tag=/^<\/?([a-z][\w-]*)/i.exec(text)[1].toLowerCase();
      if(closing){while(stack.length>1){const node=stack.pop();if(node.tagName==='textarea')node.value=node._text;if(node.tagName==='select'&&!node.value){const first=node.querySelector('option');if(first)node.value=first.value;}if(node.tagName===tag)break;}continue;}
      const node=new Element(tag),rest=text.slice(text.indexOf(tag)+tag.length,-1);
      for(const attr of rest.matchAll(/([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g))node.setAttribute(attr[1],decode(attr[2]??attr[3]??attr[4]??''));
      stack.at(-1).append(node);if(!voidTags.has(tag)&&!text.endsWith('/>'))stack.push(node);
    }
  }
  get innerHTML(){return this._html;}
  matches(selector){selector=selector.trim();if(selector.startsWith('#'))return this.id===selector.slice(1);if(selector.startsWith('.'))return (this.attributes.class||'').split(/\s+/).includes(selector.slice(1));const m=/^(\w+)?(?:\[([^=\]]+)(?:=["']?([^"'\]]+)["']?)?\])?$/.exec(selector);if(!m)return false;if(m[1]&&this.tagName!==m[1])return false;if(m[2]&&!(m[2] in this.attributes))return false;if(m[3]!==undefined&&this.attributes[m[2]]!==m[3])return false;return true;}
  querySelectorAll(selector){const options=selector.split(','),result=[];function walk(node){for(const child of node.children){if(options.some(option=>child.matches(option)))result.push(child);walk(child);}}walk(this);return result;}
  querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
  addEventListener(type,work){(this.events[type]??=[]).push(work);}
  async fire(type,extra={}){const event={type,target:this,currentTarget:this,preventDefault(){},...extra};return Promise.all((this.events[type]||[]).map(work=>work(event)));}
  reportValidity(){return this.querySelectorAll('input,textarea,select').every(node=>node.disabled||!node.required||(node.type==='checkbox'?node.checked:node.value!==''));}
  scrollIntoView(){}focus(){}close(){this.open=false;}
}
let document={body:new Element('body'),querySelector(selector){return this.body.querySelector(selector);},querySelectorAll(selector){return this.body.querySelectorAll(selector);}};
const requests=[],toasts=[],stages=[],completed=[];let apiHandler=async()=>({id:'snapshot-1',count:1}),refreshes=0;
const context={document,URL,TextEncoder,Uint8Array,console,window:{},location:{hash:'#catalog'},btoa:binary=>Buffer.from(binary,'latin1').toString('base64'),setTimeout:work=>work(),
  fetch:async(path,options)=>{const body=JSON.parse(options.body);requests.push({path,body});let data=await apiHandler(path,body);return {ok:data?.__error===undefined,status:data?.__error?400:200,headers:{get:()=> 'application/json'},json:async()=>data?.__error?{error:data.__error}:data};},
  refresh:async()=>{refreshes++;},toast:(...args)=>toasts.push(args),wireSources:()=>{},
  heading:(title,description,actions='')=>'<h1>'+title+'</h1>'+actions,openImport:()=>{},
  renderSetupWizard:()=>stages.push(context.qa.getWizard().page),completeSetupWizard:async message=>completed.push(message),
};
Object.defineProperty(context,'localStorage',{get(){throw Error('Persistent browser storage must not be used');}});
Object.defineProperty(context,'sessionStorage',{get(){throw Error('Persistent browser storage must not be used');}});
vm.createContext(context);vm.runInContext(input.production,context,{filename:'shipping-source-ui.js'});
const qa=context.qa;
function mount(markup){document.body.innerHTML=markup;return document;}
function $(selector){return document.querySelector(selector);}
function jsonClone(value){return JSON.parse(JSON.stringify(value));}
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
function fakeFile(name,text){return {name,size:Buffer.byteLength(text,'utf8'),text:async()=>text,arrayBuffer:async()=>Buffer.from(text,'utf8')};}
function source(id,changes={}){return {id,name:id,status:'implemented',free_tier:true,category:'Market prices',credential_fields:[],...changes};}
function reset(sources){mount('<div id="fetch-panel"></div>');qa.state.catalog=sources;qa.state.connections=sources.map(item=>({source_id:item.id,enabled:true}));requests.length=0;toasts.length=0;apiHandler=async()=>({id:'snapshot-1',count:1});}
function wizard(sources,selected=sources.map(item=>item.id)){
  mount('<dialog id="setup-wizard-dialog"><form id="setup-wizard-form"><div id="wizard-content"></div><div id="wizard-error"></div></form></dialog>');
  const value={inventory:{sources},selected:new Set(selected),values:{},auth:{},page:'keys',busy:false,entitled:false};qa.setWizard(value);return value;
}
(async()=>{const result=await eval('(async()=>{'+input.work+'})()');process.stdout.write(JSON.stringify(result??{ok:true}));})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
'''


@unittest.skipUnless(shutil.which('node'), 'Node.js is required for source UI execution')
class DataSourceUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (ROOT / 'web/app.js').read_text(encoding='utf-8')
        constants = []
        for name in ('$', '$$', 'escape', 'pretty', 'state', 'catalogFilters', 'format', 'when', 'sid', 'sname', 'sourceById', 'connected', 'status', 'implemented', 'fetchable', 'accessNames', 'chip', 'button', 'field', 'select', 'area'):
            constants.append(next(line.strip() for line in source.splitlines() if re.match(r'const ' + re.escape(name) + r'\s*=', line.strip())))
        groups = source[source.index('  const sourceGroups ='):source.index('  function sourceGroup(')]
        names = ('sourceGroup', 'sourceAccess', 'sourceCounts', 'credentialScope', 'credentialHelp', 'api', 'sourceCard', 'safeURL', 'catalog', 'settings', 'sourceFileImport', 'readSourceFile', 'openFetch', 'wizardSources', 'wizardKeySources', 'wizardCredentialValues', 'wizardAuth', 'wizardHasSavedField', 'captureWizardInputs', 'renderWizardKeys', 'renderWizardReview', 'wizardError', 'advanceSetupWizard', 'setWizardBusy', 'closeSetupWizard')
        functions = [shipped_function(source, name) for name in names]
        exports = ','.join(names)
        cls.production = '\n'.join(constants + [groups, 'let setupWizard=null;'] + functions + ['globalThis.qa={state,' + exports + ',setWizard:value=>setupWizard=value,getWizard:()=>setupWizard};'])

    def execute(self, work):
        result = subprocess.run([shutil.which('node'), '-e', HARNESS], input=json.dumps({'production': self.production, 'work': work}), capture_output=True, text=True, encoding='utf-8', timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_plan_groups_and_access_counts_are_distinct_contracts(self):
        result = self.execute(r'''
const rows=[source('yahoo_finance',{file_import:{parameter:'csv_text',mode:'import'}}),source('fred',{category:'Macro / rates'}),source('sedar_plus',{file_import:{parameter:'csv_text',mode:'import'}}),source('finra',{category:'Credit / short interest'}),source('google_trends',{file_import:{parameter:'csv_text',mode:'import'}}),source('noaa',{category:'Weather / climate'}),source('uspto',{category:'Patents / IP'}),source('crucix_live',{file_import:{parameter:'json_text',mode:'import'}}),source('custom_rest',{status:'configurable'}),source('planet',{status:'manual'})];
qa.state.catalog=rows;
return {groups:rows.slice(0,9).map(qa.sourceGroup),access:rows.map(qa.sourceAccess),counts:qa.sourceCounts(rows),inventoryFallback:qa.sourceAccess({id:'crucix_live',status:'implemented'}),override:qa.sourceGroup(source('other',{plan_group:'G'}))};
''')
        self.assertEqual(result['groups'], list('ACBDEFGHI'))
        self.assertEqual(result['access'], ['both', 'api', 'file', 'api', 'file', 'api', 'api', 'file', 'byo', 'unavailable'])
        self.assertIn('3 file import', result['counts'])
        self.assertIn('1 manual / candidate', result['counts'])
        self.assertEqual(result['inventoryFallback'], 'file')
        self.assertEqual(result['override'], 'G')

    def test_source_cards_do_not_offer_fake_provider_key_or_fetch_actions(self):
        result = self.execute(r'''
const manual=source('planet',{status:'manual',credential_fields:[{name:'api_key',required:true}],docs_url:'https://example.com/docs'}),file=source('aqr',{file_import:{parameter:'csv_text',mode:'import'}}),bad=source('unsafe',{name:'<img src=x onerror=alert(1)>',coverage:'<script>bad()</script>',docs_url:'javascript:alert(1)'});
qa.state.catalog=[manual,file,bad];qa.state.connections=[];
return {manual:qa.sourceCard(manual),file:qa.sourceCard(file),bad:qa.sourceCard(bad)};
''')
        self.assertIn('data-byo="planet"', result['manual'])
        self.assertNotIn('data-connect=', result['manual'])
        self.assertNotIn('data-fetch=', result['manual'])
        self.assertIn('Import file', result['file'])
        self.assertIn('File import', result['file'])
        self.assertNotIn('<img', result['bad'])
        self.assertNotIn('<script>', result['bad'])
        self.assertNotIn('href="javascript:', result['bad'])

    def test_catalog_section_status_access_and_search_filters_execute(self):
        self.execute(r'''
mount('<main id="workspace"></main>');qa.state.catalog=[source('fred',{category:'Macro / rates'}),source('aqr',{file_import:{parameter:'csv_text',mode:'import'}}),source('marine_cadastre',{category:'Shipping / ports',file_import:{parameter:'csv_text',mode:'csv_import'}}),source('planet',{category:'Satellite / geospatial',status:'manual',free_tier:false}),source('uspto',{category:'Patents / IP',sample_params:{query:'electric batteries'}})];qa.state.connections=[];qa.catalog();
const ids=()=>$('#source-results').querySelectorAll('[data-source-id]').map(row=>row.dataset.sourceId);assert.deepEqual(ids(),['fred','aqr','marine_cadastre','uspto']);$('#category-filter').value='C';await $('#category-filter').fire('change');assert.deepEqual(ids(),['fred','aqr']);assert.match($('#source-count').textContent,/2 sources/);assert.match($('#source-results').textContent,/1 file import/);
$('#category-filter').value='F';$('#access-filter').value='';$('#status-filter').value='';await $('#access-filter').fire('change');assert.deepEqual(ids(),['marine_cadastre','planet']);assert.match($('#source-results').textContent,/manual \/ candidate/);$('#status-filter').value='other';await $('#status-filter').fire('change');assert.deepEqual(ids(),['planet']);$('#status-filter').value='ready';$('#category-filter').value='';$('#source-search').value='electric batteries';await $('#source-search').fire('input');assert.deepEqual(ids(),['uspto']);
''')

    def test_catalog_filters_survive_rerender_without_browser_storage(self):
        self.execute(r'''
mount('<main id="workspace"></main>');qa.state.catalog=[source('planet',{category:'Satellite / geospatial',status:'manual',free_tier:false})];qa.catalog();
$('#source-search').value='planet';$('#category-filter').value='F';$('#access-filter').value='paid';$('#status-filter').value='other';await $('#source-search').fire('input');
qa.catalog();assert.equal($('#source-search').value,'planet');assert.equal($('#category-filter').value,'F');assert.equal($('#access-filter').value,'paid');assert.equal($('#status-filter').value,'other');assert.match($('#source-results').textContent,/planet/);
''')

    def test_settings_list_excludes_unimplemented_paid_provider_key_forms(self):
        self.execute(r'''
mount('<main id="workspace"></main>');qa.state.catalog=[source('fred',{category:'Macro / rates',key_required:true,credential_fields:[{name:'api_key',required:true,secret:true}]}),source('planet',{category:'Satellite / geospatial',status:'manual',free_tier:false,credential_fields:[{name:'api_key',required:true,secret:true}]}),source('custom_rest',{status:'configurable',free_tier:false,credential_fields:[{name:'api_key',required:false,secret:true}]})];qa.state.connections=[];qa.settings();const actions=$('#workspace').querySelectorAll('[data-connect]').map(node=>node.dataset.connect);assert.deepEqual(actions,['fred','custom_rest']);assert.equal(actions.includes('planet'),false);assert.match($('#workspace').textContent,/C · Economics/);assert.match($('#workspace').textContent,/I · Bring your own/);
''')

    def test_large_json_text_and_explicit_xlsx_encoding_preserve_exact_content(self):
        result = self.execute(r'''
const text=JSON.stringify({notes:'café Δ 😀 <script>data only</script>\n'.repeat(500)}),json={parameter:'json_text',mode:'import',accept:'.json',max_bytes:65536};
let binaryReads=0;const file=fakeFile('large.json',text);file.arrayBuffer=async()=>{binaryReads++;throw Error('must not read JSON as XLSX');};
assert.equal(await qa.readSourceFile(file,json),text);assert.equal(binaryReads,0);
const binary=Buffer.from([80,75,0,255,128,1,2]),xlsx={parameter:'xlsx_base64',mode:'import',accept:'.xlsx',max_bytes:100};
const encoded=await qa.readSourceFile({name:'data.xlsx',size:binary.length,arrayBuffer:async()=>binary},xlsx);
assert.equal(encoded,binary.toString('base64'));
return {bytes:Buffer.byteLength(text),encoded};
''')
        self.assertGreater(result['bytes'], 12000)
        self.assertEqual(result['encoded'], 'UEsA/4ABAg==')

    def test_file_size_extension_and_binary_text_rejections_happen_before_request(self):
        self.execute(r'''
const config={parameter:'json_text',mode:'import',accept:'.json',max_bytes:20};
await assert.rejects(qa.readSourceFile(fakeFile('bad.csv','{}'),config),/supported file/);
await assert.rejects(qa.readSourceFile(fakeFile('large.json','x'.repeat(21)),config),/at most/);
await assert.rejects(qa.readSourceFile({name:'lying.json',size:1,text:async()=> 'é'.repeat(11)},config),/text import limit/);
await assert.rejects(qa.readSourceFile(fakeFile('binary.json','a\0b'),config),/binary files/);
assert.equal(requests.length,0);
''')

    def test_upload_injects_payload_and_mode_only_on_submit_and_clears_after_success(self):
        self.execute(r'''
const row=source('crucix_live',{file_import:{parameter:'json_text',mode:'import',accept:'.json',max_bytes:65536},sample_params:{mode:'import',limit:250}});reset([row]);qa.openFetch(row.id);
const text=JSON.stringify({data:'café <img src=x onerror=alert(1)>\n'.repeat(500)}),picker=$('#fetch-provider-file');picker.files=[fakeFile('<img src=x>.json',text)];await picker.fire('change');
assert.equal($('#fetch-input-mode').value,'file');assert.equal(JSON.parse($('#fetch-parameters').value).mode,'import');assert.equal($('#fetch-parameters').value.includes('café'),false);assert.equal($('#fetch-panel').querySelector('img'),null);assert.equal(requests.length,0);
await $('#fetch-form').fire('submit');assert.equal(requests.length,1);assert.equal(requests[0].path,'/api/data/fetch');assert.equal(requests[0].body.params.json_text,text);assert.equal(requests[0].body.params.mode,'import');assert.equal(requests[0].body.params.limit,250);assert.equal(picker.files.length,0);assert.equal($('#fetch-submit').disabled,false);assert.equal($('#fetch-panel').querySelector('img'),null);
''')

    def test_switching_import_to_api_removes_file_and_preserves_explicit_api_parameters(self):
        self.execute(r'''
const row=source('finra',{file_import:{parameter:'csv_text',mode:'treasury_csv',accept:'.csv',max_bytes:65536},sample_params:{mode:'treasury_daily',limit:25,offset:50}});reset([row]);qa.openFetch(row.id);
const mode=$('#fetch-input-mode');mode.value='file';await mode.fire('change');const picker=$('#fetch-provider-file');picker.files=[fakeFile('export.csv','tradeDate,productCategory\n2026-12-07,Bills')];await picker.fire('change');
mode.value='api';await mode.fire('change');assert.equal(picker.files.length,0);$('#fetch-parameters').value=JSON.stringify({mode:'short_volume',date:'2026-12-04',limit:17,csv_text:'stale payload'});
await $('#fetch-form').fire('submit');assert.equal(requests[0].body.params.mode,'short_volume');assert.equal(requests[0].body.params.limit,17);assert.equal(requests[0].body.params.date,'2026-12-04');assert.equal(requests[0].body.params.csv_text,undefined);assert.equal(JSON.parse($('#fetch-parameters').value).mode,'short_volume');
''')

    def test_busy_errors_disable_duplicate_submit_and_keep_file_available_for_retry(self):
        self.execute(r'''
const row=source('crucix_live',{file_import:{parameter:'json_text',mode:'import',accept:'.json',max_bytes:65536},sample_params:{mode:'import'}});reset([row]);qa.openFetch(row.id);const picker=$('#fetch-provider-file');picker.files=[fakeFile('data.json','{"one":1}')];await picker.fire('change');
const pending=deferred();apiHandler=async()=>pending.promise;const form=$('#fetch-form'),first=form.fire('submit');await Promise.resolve();assert.equal($('#fetch-submit').disabled,true);assert.equal($('#fetch-input-mode').disabled,true);assert.equal($('#fetch-parameters').disabled,true);await form.fire('submit');assert.equal(requests.length,1);
pending.resolve({__error:'<img src=x onerror=alert(1)> access denied'});await first;assert.equal($('#fetch-submit').disabled,false);assert.equal($('#fetch-input-mode').disabled,false);assert.equal(picker.disabled,false);assert.equal(picker.files.length,1);assert.equal($('#fetch-result').querySelector('img'),null);assert.ok($('#fetch-result').textContent.includes('access denied'));
apiHandler=async()=>({id:'success'});await form.fire('submit');assert.equal(requests.length,2);assert.equal(requests[1].body.params.json_text,'{"one":1}');assert.equal(picker.files.length,0);
''')

    def test_stale_file_reads_and_detached_forms_cannot_overwrite_current_input(self):
        self.execute(r'''
const row=source('crucix_live',{file_import:{parameter:'json_text',mode:'import',accept:'.json',max_bytes:65536},sample_params:{mode:'import'}});reset([row]);qa.openFetch(row.id);const old=deferred(),picker=$('#fetch-provider-file');picker.files=[{name:'old.json',size:10,text:async()=>old.promise}];const oldReading=picker.fire('change');picker.files=[fakeFile('new.json','{"new":true}')];await picker.fire('change');old.resolve('{"old":true}');await oldReading;assert.ok($('#fetch-file-status').textContent.includes('new.json'));await $('#fetch-form').fire('submit');assert.equal(requests[0].body.params.json_text,'{"new":true}');
const pending=deferred();apiHandler=async()=>pending.promise;qa.openFetch(row.id);const obsolete=$('#fetch-form');$('#fetch-provider-file').files=[fakeFile('detached.json','{}')];await $('#fetch-provider-file').fire('change');const response=obsolete.fire('submit');qa.openFetch(row.id);const current=$('#fetch-form');pending.resolve({id:'obsolete'});await response;assert.equal(current,$('#fetch-form'));assert.equal($('#fetch-result').textContent,'');assert.equal($('#fetch-submit').disabled,false);
''')

    def test_missing_file_required_import_parameter_and_unsafe_result_text_fail_safely(self):
        self.execute(r'''
const row=source('issuer_rss',{file_import:{parameter:'xml_text',mode:'import',accept:'.xml',max_bytes:65536,required_params:['source_url']},sample_params:{mode:'import'}});reset([row]);qa.openFetch(row.id);await $('#fetch-form').fire('submit');assert.equal(requests.length,0);assert.match($('#fetch-result').textContent,/Choose a provider export/);
$('#fetch-provider-file').files=[fakeFile('feed.xml','<rss/>')];await $('#fetch-provider-file').fire('change');await $('#fetch-form').fire('submit');assert.equal(requests.length,0);assert.match($('#fetch-result').textContent,/source_url/);$('#fetch-parameters').value=JSON.stringify({source_url:'https://issuer.example/feed'});apiHandler=async()=>({id:'<script>untrusted</script>'});await $('#fetch-form').fire('submit');assert.equal(requests[0].body.params.mode,'import');assert.equal(requests[0].body.params.xml_text,'<rss/>');assert.equal($('#fetch-result').querySelector('script'),null);
''')

    def test_batch_keys_render_selected_fields_mask_secrets_and_preserve_in_memory(self):
        self.execute(r'''
const rows=[source('fred',{name:'FRED',credential_fields:[{name:'api_key',label:'Free API key',secret:true,required:true}],saved_fields:['api_key']}),source('census',{name:'Census',credential_fields:[{name:'api_key',label:'Optional free key',secret:true,required:false}]}),source('sec_archive',{credential_fields:[{name:'user_agent',label:'Application and contact',secret:false,required:true}]}),source('unused',{credential_fields:[{name:'api_key',label:'Unused required key',secret:true,required:true}]})];
const value=wizard(rows,['fred','census','sec_archive']);qa.renderWizardKeys();const panels=$('#wizard-content').querySelectorAll('[data-wizard-provider]');assert.equal(panels.length,3);assert.equal(panels.some(panel=>panel.dataset.wizardProvider==='unused'),false);
const saved=panels[0].querySelector('input'),optional=panels[1].querySelector('input'),identity=panels[2].querySelector('input');assert.equal(saved.type,'password');assert.equal(saved.required,false);assert.match(saved.attributes.placeholder,/Saved/);assert.equal(optional.type,'password');assert.equal(optional.required,false);assert.equal(identity.type,'text');assert.equal(identity.required,true);
optional.value='private-census-key';identity.value='QuantLab2 owner@example.com';qa.captureWizardInputs();assert.equal(value.values.census.api_key,'private-census-key');assert.equal(value.values.sec_archive.user_agent,'QuantLab2 owner@example.com');assert.equal(value.values.unused,undefined);assert.equal($('#wizard-content').innerHTML.includes('private-census-key'),false);
qa.renderWizardReview();assert.equal($('#wizard-content').textContent.includes('private-census-key'),false);assert.equal($('#wizard-content').textContent.includes('owner@example.com'),false);assert.ok($('#wizard-content').textContent.includes('provided'));value.page='keys';qa.renderWizardKeys();assert.equal($('#wizard-content').querySelectorAll('[data-wizard-provider]')[1].querySelector('input').value,'private-census-key');
''')

    def test_batch_keys_advance_once_and_submit_only_selected_connections(self):
        self.execute(r'''
const rows=[source('fred',{credential_fields:[{name:'api_key',label:'Key',secret:true,required:true}],saved_fields:['api_key']}),source('census',{credential_fields:[{name:'api_key',label:'Key',secret:true,required:false}]}),source('unused',{credential_fields:[{name:'api_key',label:'Key',secret:true,required:true}]})];const value=wizard(rows,['fred','census']);qa.renderWizardKeys();$('#wizard-content').querySelectorAll('[data-wizard-provider]')[1].querySelector('input').value='provided-key';await qa.advanceSetupWizard();assert.equal(value.page,'review');assert.deepEqual(stages,['review']);assert.equal(requests.length,0);
qa.renderWizardReview();$('#wizard-entitlement').checked=true;apiHandler=async()=>({setup_complete:true});await qa.advanceSetupWizard();assert.equal(requests.length,1);assert.equal(requests[0].path,'/api/setup-wizard');assert.deepEqual(requests[0].body.source_ids,['fred','census']);assert.deepEqual(requests[0].body.connections.map(row=>row.source_id),['fred','census']);assert.deepEqual(requests[0].body.connections[0].credentials,{});assert.equal(requests[0].body.connections[1].credentials.api_key,'provided-key');assert.equal(completed.length,1);
''')

    def test_conditional_api_credentials_are_described_without_forcing_file_import_keys(self):
        self.execute(r'''
const rows=[source('uspto',{credential_fields:[{name:'api_key',label:'API key',required:false,secret:true,required_for_modes:['api']}]}),source('finra',{credential_fields:[{name:'client_id',label:'Public client ID',required:false,secret:true},{name:'client_secret',label:'Client secret',required:false,secret:true},{name:'access_token',label:'Access token',required:false,secret:true}]}),source('world_monitor',{credential_fields:[{name:'api_key',label:'Hosted API key',required:false,secret:true}]})];wizard(rows);qa.renderWizardKeys();const panels=$('#wizard-content').querySelectorAll('[data-wizard-provider]');assert.match(panels[0].textContent,/API access/);assert.match(panels[1].textContent,/API access/);assert.match(panels[2].textContent,/paid API only/);assert.ok($('#wizard-content').querySelectorAll('[data-wizard-credential]').every(input=>input.required===false&&input.type==='password'));await qa.advanceSetupWizard();assert.equal(qa.getWizard().page,'review');assert.equal(requests.length,0);
''')

    def test_batch_browser_session_fields_capture_independently_and_cancel_clears(self):
        self.execute(r'''
const rows=[source('custom_rest',{status:'configurable',credential_fields:[{name:'api_key',secret:true,required:false}],session_auth:{auth_kind:'browser_session',session_login_url:'https://provider.example/login'}}),source('ibkr_gateway',{credential_fields:[{name:'port',secret:false,required:false}],session_auth:{auth_kind:'browser_session',session_login_url:'https://localhost:5000'}})];const value=wizard(rows);qa.renderWizardKeys();const panels=$('#wizard-content').querySelectorAll('[data-wizard-provider]');panels[0].querySelector('[data-wizard-credential]').value='private-key';panels[0].querySelector('[data-wizard-login-instructions]').value='Complete provider MFA';panels[1].querySelector('[data-wizard-credential]').value='5002';qa.captureWizardInputs();assert.equal(value.auth.custom_rest.session_login_url,'https://provider.example/login');assert.equal(value.auth.custom_rest.manual_instructions,'Complete provider MFA');assert.equal(value.auth.ibkr_gateway.session_login_url,'https://localhost:5002');qa.closeSetupWizard();assert.equal(qa.getWizard(),null);assert.equal($('#wizard-content').textContent,'');assert.deepEqual(jsonClone(value.values),{});assert.deepEqual(jsonClone(value.auth),{});
''')


if __name__ == '__main__':
    unittest.main()
