import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
const root=fileURLToPath(new URL('../../../',import.meta.url));
const code=name=>readFileSync(new URL(name,import.meta.url),'utf8');
function run(source,name){
 const result=spawnSync(process.execPath,['--input-type=module','-e',source],{cwd:root,input:JSON.stringify({case:name}),encoding:'utf8',timeout:25000});
 assert.equal(result.status,0,result.stdout+'\n'+result.stderr);return JSON.parse(result.stdout);
}
const helpers=code('helper-harness.mjs');
for(const name of run(helpers,'__list__'))test('state / '+name,()=>assert.deepEqual(run(helpers,name),{case:name,passed:true}));
const forms=code('forms-harness.mjs');
for(const name of ['boolean_matrix','field_paths','aggregate_count','directions','remove_fields','accessible_names','text_review_settings'])test('React form / '+name,()=>assert.deepEqual(run(forms,name),{case:name,passed:true}));
const assets=code('assets-harness.mjs');
for(const name of ['csv_header','file_options','file_dialog','result_paths'])test('research file / '+name,()=>assert.deepEqual(run(assets,name),{case:name,passed:true}));
