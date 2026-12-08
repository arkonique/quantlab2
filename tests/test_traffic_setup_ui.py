"""Run the production traffic settings against a synthetic DOM and local API.

Checks cover request/state/secret handling, not browser layout or live providers.
"""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from tests.test_data_source_ui import HARNESS as SOURCE_HARNESS


ROOT = Path(__file__).resolve().parents[1]
HARNESS = SOURCE_HARNESS.split("const requests=[],toasts=[]", 1)[0] + r'''
document.createElement=tag=>new Element(tag);
Object.defineProperty(Element.prototype,'className',{get(){return this.attributes.class||'';},set(value){this.attributes.class=String(value);}});
Object.defineProperty(Element.prototype,'classList',{get(){return {add:(...names)=>{this.className=[...new Set([...this.className.split(/\s+/),...names])].join(' ');}};}});
const copy=value=>JSON.parse(JSON.stringify(value));
const key={name:'api_key',label:'Issued state API key',secret:true,required:true},user={name:'username',label:'Issued feed username',secret:false,required:true},password={name:'password',label:'Issued feed password',secret:true,required:true};
const catalog=[
 {id:'alaska_511',name:'Alaska511',status:'implemented',credential_fields:[key],coverage:'Selected Alaska roads',docs_url:'https://511.alaska.gov/developers/doc'},
 {id:'penndot_traffic',name:'PennDOT events',status:'implemented',credential_fields:[user,password],docs_url:'https://www.pa.gov/api'},
 {id:'minnesota_511',name:'Minnesota approved JSON',status:'implemented',credential_fields:[user,password],docs_url:'https://mn.carsprogram.org/console'},
 {id:'ontario_511',name:'Ontario511',status:'implemented',credential_fields:[key],docs_url:'https://511on.ca/developers/doc'},
 {id:'colorado_traffic',name:'Colorado public cameras',status:'implemented',credential_fields:[],docs_url:'https://www.cotrip.org/'},
 {id:'unsupported',name:'Unsupported camera feed',status:'candidate',credential_fields:[key],docs_url:'https://example.com/'},
];
const metadata={providers:catalog.map(source=>({source_id:source.id,state_codes:[{alaska_511:'AK',penndot_traffic:'PA',minnesota_511:'MN',ontario_511:'ON',colorado_traffic:'CO',unsupported:'WV'}[source.id]],registration_url:'https://example.com/access',docs_url:source.docs_url})),coverage:[
 {state:'AK',state_name:'Alaska',work_zone_feeds:[],camera_source_id:'alaska_511',camera_credentials_required:true,registered_state_event_source_ids:['alaska_511']},
 {state:'CO',state_name:'Colorado',work_zone_feeds:[{feed_id:'co',adapter_endpoint_approved:true,requires_key:false}],camera_source_id:'colorado_traffic',camera_credentials_required:false},
 {state:'MN',state_name:'Minnesota',work_zone_feeds:[],additional_agency_event_source_ids:['minnesota_511']},
 {state:'PA',state_name:'Pennsylvania',work_zone_feeds:[],additional_agency_event_source_ids:['penndot_traffic']},
 {state:'WV',state_name:'West Virginia',work_zone_feeds:[],camera_source_id:null},
]};
let inventory={sources:catalog.map(source=>({...copy(source),configured:false,saved_fields:[],missing_fields:source.credential_fields.filter(field=>field.required).map(field=>field.name),entitlement_sufficient:false}))};
const requests=[];let postOverride=null,refreshes=0;
const context={document,URL,console,window:{},fetch:async(path,options)=>{
 const body=options.body===undefined?undefined:JSON.parse(options.body);requests.push({path,method:options.method,body});
 let value;
 if(path==='/api/traffic/setup')value=copy(metadata);
 else if(path==='/api/setup-wizard')value=copy(inventory);
 else if(postOverride)value=await postOverride(path,body);
 if(value===undefined&&path==='/api/connections'){
  const saved=inventory.sources.find(source=>source.id===body.source_id);
  saved.saved_fields=[...new Set([...saved.saved_fields,...Object.keys(body.credentials)])];saved.configured=true;saved.missing_fields=saved.credential_fields.filter(field=>field.required&&!saved.saved_fields.includes(field.name)).map(field=>field.name);saved.entitlement_sufficient=true;
  value={source_id:body.source_id,credential_names:saved.saved_fields};
 }
 if(value===undefined&&path==='/api/validation')value={sources:[{source_id:body.sources[0],status:'passed',count:7}]};
 assert.notEqual(value,undefined,'Unexpected API request '+path);
 return {ok:!value.__error,json:async()=>value.__error?{error:value.__error}:value};
}};
Object.defineProperty(context,'localStorage',{get(){throw Error('No persistent browser storage');}});
Object.defineProperty(context,'sessionStorage',{get(){throw Error('No persistent browser storage');}});
vm.createContext(context);vm.runInContext(input.production,context,{filename:'traffic-setup.js'});
const qa=context.window.QuantLabTrafficSetup;
const host=new Element('section');document.body.append(host);
const $=selector=>host.querySelector(selector);
const choose=async id=>{const row=$('[data-traffic-provider="'+id+'"]');assert.ok(row);await row.fire('click');};
const mount=()=>qa.mount(host,{catalog,onSaved:async()=>{refreshes++;}});
const saved=id=>inventory.sources.find(source=>source.id===id);
const posts=()=>requests.filter(request=>request.method==='POST');
const deferred=()=>{let resolve;const promise=new Promise(done=>resolve=done);return {promise,resolve};};
(async()=>{await eval('(async()=>{'+input.work+'})()');process.stdout.write(JSON.stringify({passed:true}));})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
'''


@unittest.skipUnless(shutil.which("node"), "Node is required for traffic setup execution")
class TrafficSetupUITests(unittest.TestCase):
    def execute(self, work):
        result = subprocess.run([shutil.which("node"), "-e", HARNESS],
            input=json.dumps({"production": (ROOT / "web/traffic-setup.js").read_text(encoding="utf-8"), "work": work}),
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"passed": True})

    def test_mount_lists_only_implemented_credential_providers_without_requests_to_them(self):
        self.execute(r'''
await mount();assert.deepEqual(requests.map(row=>row.path),['/api/traffic/setup','/api/setup-wizard']);assert.equal(posts().length,0);
assert.equal(host.querySelectorAll('[data-traffic-provider]').length,4);assert.equal($('[data-traffic-provider="unsupported"]'),null);
assert.match(host.textContent,/Keyless coverage · 1 adapters/);assert.match(host.textContent,/Colorado/);assert.match(host.textContent,/No camera adapter/);assert.match(host.textContent,/Ontario/);
assert.equal($('#traffic-provider-form'),null);assert.ok(inventory.sources.every(source=>!source.configured));
''')

    def test_selected_api_key_is_masked_and_empty_optional_provider_is_never_created(self):
        self.execute(r'''
await mount();await choose('alaska_511');const input=$('[data-traffic-credential="api_key"]');assert.equal(input.type,'password');assert.equal(input.required,true);assert.equal(input.value,'');assert.equal($('#traffic-test').disabled,true);
$('#traffic-permitted').checked=true;await $('#traffic-provider-form').fire('submit');assert.equal(posts().length,0);assert.match($('#traffic-status').textContent,/Enter Issued state API key/);
input.value='SYNTHETIC-ALASKA-KEY';await $('#traffic-provider-form').fire('submit');assert.equal(posts().length,1);assert.equal(posts()[0].body.source_id,'alaska_511');assert.equal(posts()[0].body.credentials.api_key,'SYNTHETIC-ALASKA-KEY');assert.equal(posts()[0].body.preserve_credentials,true);assert.equal(saved('penndot_traffic').configured,false);assert.equal(saved('ontario_511').configured,false);
assert.equal(input.value,'');assert.equal($('[data-traffic-credential="api_key"]').value,'');assert.equal(host.textContent.includes('SYNTHETIC-ALASKA-KEY'),false);assert.equal(refreshes,1);assert.match($('#traffic-status').textContent,/No provider request/);
''')

    def test_saved_credentials_are_never_prefilled_and_blank_preserves_all_values(self):
        self.execute(r'''
Object.assign(saved('alaska_511'),{configured:true,saved_fields:['api_key'],missing_fields:[],entitlement_sufficient:true});await mount();await choose('alaska_511');assert.equal($('[data-traffic-credential="api_key"]').value,'');assert.equal($('[data-traffic-credential="api_key"]').required,false);assert.equal($('#traffic-permitted').checked,true);
await $('#traffic-provider-form').fire('submit');assert.deepEqual(posts()[0].body.credentials,{});assert.equal(posts()[0].body.preserve_credentials,true);assert.equal($('#traffic-test').disabled,false);
''')

    def test_approved_basic_auth_forms_use_issued_feed_labels_and_require_both_parts(self):
        self.execute(r'''
await mount();for(const id of ['penndot_traffic','minnesota_511']){await choose(id);assert.match(host.textContent,/Website login credentials are not requested/);assert.equal($('[data-traffic-credential="username"]').type,'text');assert.equal($('[data-traffic-credential="password"]').type,'password');}
$('#traffic-permitted').checked=true;$('[data-traffic-credential="username"]').value='issued-json-user';await $('#traffic-provider-form').fire('submit');assert.equal(posts().length,0);assert.match($('#traffic-status').textContent,/Issued feed password/);
$('[data-traffic-credential="password"]').value='issued-json-password';await $('#traffic-provider-form').fire('submit');assert.equal(posts().length,1);assert.deepEqual(posts()[0].body.credentials,{username:'issued-json-user',password:'issued-json-password'});
''')

    def test_partial_update_keeps_saved_basic_password_without_reentry(self):
        self.execute(r'''
Object.assign(saved('penndot_traffic'),{configured:true,saved_fields:['username','password'],missing_fields:[],entitlement_sufficient:true});await mount();await choose('penndot_traffic');$('[data-traffic-credential="username"]').value='new-issued-user';await $('#traffic-provider-form').fire('submit');assert.deepEqual(posts()[0].body.credentials,{username:'new-issued-user'});assert.equal(posts()[0].body.preserve_credentials,true);assert.ok(saved('penndot_traffic').saved_fields.includes('password'));
''')

    def test_use_permission_is_explicit_and_no_unsaved_provider_is_enabled(self):
        self.execute(r'''
await mount();await choose('alaska_511');$('[data-traffic-credential="api_key"]').value='synthetic-key';await $('#traffic-provider-form').fire('submit');assert.equal(posts().length,0);assert.match($('#traffic-status').textContent,/Confirm permitted/);assert.ok(inventory.sources.every(row=>!row.configured));
''')

    def test_test_is_explicit_only_uses_saved_source_id_and_blocks_unsaved_edits(self):
        self.execute(r'''
Object.assign(saved('alaska_511'),{configured:true,saved_fields:['api_key'],missing_fields:[],entitlement_sufficient:true});await mount();await choose('alaska_511');assert.equal(posts().length,0);
const input=$('[data-traffic-credential="api_key"]');input.value='unsaved-key';await $('#traffic-test').fire('click');assert.equal(posts().length,0);assert.match($('#traffic-status').textContent,/Save or clear/);await $('#traffic-clear').fire('click');await $('#traffic-test').fire('click');assert.equal(posts().length,1);assert.equal(posts()[0].path,'/api/validation');assert.deepEqual(posts()[0].body,{sources:['alaska_511']});assert.match($('#traffic-status').textContent,/passed · 7 records/);
''')

    def test_typed_values_survive_search_and_switch_requires_save_or_clear(self):
        self.execute(r'''
await mount();await choose('alaska_511');const input=$('[data-traffic-credential="api_key"]');input.value='unsaved-key';const search=$('[aria-label="Find traffic provider"]');search.value='Minnesota';await search.fire('input');assert.equal(input.value,'unsaved-key');await choose('minnesota_511');assert.equal($('#traffic-provider-form').querySelector('[data-traffic-credential="api_key"]'),input);assert.match($('#traffic-status').textContent,/Save or clear/);await $('#traffic-clear').fire('click');await choose('minnesota_511');assert.equal(input.value,'');assert.ok($('[data-traffic-credential="password"]'));
''')

    def test_reselecting_current_provider_keeps_unsaved_values(self):
        self.execute(r'''
await mount();await choose('ontario_511');const input=$('[data-traffic-credential="api_key"]');input.value='unsaved-ontario';await choose('ontario_511');assert.equal($('[data-traffic-credential="api_key"]'),input);assert.equal(input.value,'unsaved-ontario');assert.equal(posts().length,0);
''')

    def test_california_new_york_and_ontario_are_pinned_without_fake_key_fields(self):
        self.execute(r'''
for(const [id,state,name] of [['caltrans','CA','California cameras'],['new_york_511','NY','New York public cameras and events']]){const source={id,name,status:'implemented',credential_fields:[],coverage:name,docs_url:'https://example.com/docs'};catalog.push(source);inventory.sources.push({...source,configured:false,saved_fields:[],missing_fields:[]});metadata.providers.push({source_id:id,state_codes:[state],docs_url:source.docs_url});metadata.coverage.push({state,state_name:state==='CA'?'California':'New York',camera_source_id:id,camera_credentials_required:false,work_zone_feeds:[]});}
let opened;context.window.QuantLabApp={openSource:id=>{opened=id;}};await mount();const cards=host.querySelectorAll('[data-traffic-priority]');assert.deepEqual(cards.map(card=>card.getAttribute('data-traffic-priority')),['caltrans','new_york_511','ontario_511']);for(const card of cards.slice(0,2)){assert.match(card.textContent,/No API key/);assert.equal(card.querySelector('input'),null);}await cards[0].querySelector('button').fire('click');assert.equal(opened,'caltrans');assert.equal(posts().length,0);assert.equal($('[data-traffic-provider="caltrans"]'),null);await cards[2].querySelector('button').fire('click');assert.ok($('[data-traffic-credential="api_key"]'));assert.equal(posts().length,0);
''')

    def test_duplicate_submit_and_detached_save_cannot_update_another_view(self):
        self.execute(r'''
await mount();await choose('alaska_511');const input=$('[data-traffic-credential="api_key"]');input.value='temporary-key';$('#traffic-permitted').checked=true;const pending=deferred();postOverride=async()=>pending.promise;const form=$('#traffic-provider-form'),first=form.fire('submit');await Promise.resolve();assert.equal($('#traffic-save').disabled,true);await form.fire('submit');assert.equal(posts().length,1);qa.dispose();assert.equal(input.value,'');assert.equal(host.children.length,0);pending.resolve({source_id:'alaska_511'});await first;assert.equal(host.children.length,0);assert.equal(refreshes,0);
''')

    def test_failed_save_retains_input_for_retry_and_renders_error_as_text(self):
        self.execute(r'''
await mount();await choose('alaska_511');const input=$('[data-traffic-credential="api_key"]');input.value='retry-key';$('#traffic-permitted').checked=true;postOverride=async()=>({__error:'<img src=x onerror=bad()> access denied'});await $('#traffic-provider-form').fire('submit');assert.equal(input.value,'retry-key');assert.equal($('#traffic-save').disabled,false);assert.match($('#traffic-status').textContent,/access denied/);assert.equal(host.querySelector('img'),null);
''')

    def test_unreadable_vault_needs_full_reentry_and_does_not_claim_saved_access(self):
        self.execute(r'''
Object.assign(saved('penndot_traffic'),{configured:true,saved_fields:['username','password'],missing_fields:[],entitlement_sufficient:true,credentials_unavailable:true});await mount();await choose('penndot_traffic');assert.equal($('#traffic-test').disabled,true);assert.equal($('[data-traffic-credential="username"]').required,true);await $('#traffic-provider-form').fire('submit');assert.equal(posts().length,0);$('[data-traffic-credential="username"]').value='issued-user';$('[data-traffic-credential="password"]').value='issued-password';await $('#traffic-provider-form').fire('submit');assert.equal(posts()[0].body.preserve_credentials,false);
''')

    def test_provider_strings_and_links_are_inert_and_unsupported_inputs_stay_absent(self):
        self.execute(r'''
catalog[0].name='<img src=x onerror=bad()>';catalog[0].docs_url='javascript:bad()';metadata.providers[0].registration_url='https://username:password@example.com/';metadata.providers[0].docs_url='javascript:bad()';await mount();await choose('alaska_511');assert.equal(host.querySelector('img'),null);assert.ok(host.textContent.includes('<img'));assert.ok(host.querySelectorAll('a').every(node=>!node.href.startsWith('javascript:')&&!node.href.includes('username:password')));assert.equal($('[data-traffic-provider="unsupported"]'),null);
''')
