import fs from 'node:fs';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {build} from './ui/workflow/node_modules/esbuild/lib/main.js';
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const source=`
import React from './ui/workflow/node_modules/react/index.js';
import {renderToStaticMarkup} from './ui/workflow/node_modules/react-dom/server.node.js';
import {ValueEditor,RequestEditor,FieldPicker,TextSettings} from './ui/workflow/src/forms.jsx';
const choose=${JSON.stringify(input.case)},noop=()=>{},fields=[{path:['event_time'],label:'Event time'},{path:['nested','value'],label:'Nested value'}];
let element;
if(choose==='boolean_matrix')element=<ValueEditor value={[[false,true]]} path={['params','tradable']} request={{}} onChange={noop}/>;
if(choose==='field_paths')element=<div><FieldPicker label="Single" value="event_time" fields={fields} onChange={noop}/><FieldPicker label="Multiple" multiple value={['event_time',['nested','value']]} fields={fields} onChange={noop}/><FieldPicker label="Nested" value={['nested','value']} fields={fields} onChange={noop}/></div>;
if(choose==='aggregate_count')element=<div><section id="aggregate"><ValueEditor value="mean" path={['operations',0,'metrics','value','method']} request={{operations:[{op:'aggregate',metrics:{value:{field:'x',method:'mean'}}}]}} onChange={noop}/></section><section id="rolling"><ValueEditor value="mean" path={['operations',0,'method']} request={{operations:[{op:'rolling',method:'mean'}]}} onChange={noop}/></section></div>;
if(choose==='directions')element=<div><section id="sort"><ValueEditor value="asc" path={['params','order_by',0,'direction']} request={{source_id:'public_arcgis',params:{order_by:[{field:'name',direction:'asc'}]}}} onChange={noop}/></section><section id="returns"><ValueEditor value="backward" path={['operations',0,'direction']} request={{operations:[{op:'returns',direction:'backward'}]}} onChange={noop}/></section></div>;
if(choose==='remove_fields')element=<RequestEditor request={{optional_object:{},optional_array:[],optional_scalar:''}} onChange={noop} onDelete={noop} options={{}}/>;
if(choose==='accessible_names')element=<div><FieldPicker label="Lon" value={['nested','value']} fields={fields} onChange={noop}/><section id="source"><ValueEditor value="query" path={['params','mode']} request={{}} onChange={noop}/><ValueEditor value="none" path={['params','calibration']} request={{}} onChange={noop}/></section><section id="advanced"><ValueEditor value="globe" path={['spec','type']} request={{}} onChange={noop} options={{ariaPrefix:'Advanced '}}/></section></div>;
if(choose==='text_review_settings')element=<div><section id="before"><TextSettings previewReady={false}><ValueEditor value="revenue" path={['terms',0]} request={{}} onChange={noop}/></TextSettings></section><section id="after"><TextSettings previewReady><ValueEditor value="revenue" path={['terms',0]} request={{}} onChange={noop}/></TextSettings><h3>Review text evidence</h3></section></div>;
export const markup=renderToStaticMarkup(element);
`;
const result=await build({stdin:{contents:source,resolveDir:process.cwd(),loader:'jsx'},bundle:true,write:false,platform:'node',format:'cjs',target:'node18',logLevel:'silent'});
const target={exports:{}};
new Function('require','module','exports',result.outputFiles[0].text)(createRequire(import.meta.url),target,target.exports);
const html=target.exports.markup;
const section=id=>{const match=html.match(new RegExp('<section id="'+id+'">([\\s\\S]*?)<\\/section>'));assert.ok(match);return match[1];};
if(input.case==='boolean_matrix'){
 assert.equal((html.match(/<input\b[^>]*type="checkbox"/g)||[]).length,2);
 assert.equal((html.match(/<input\b[^>]*checked=""/g)||[]).length,1);
}
if(input.case==='field_paths'){
 const selected=[...html.matchAll(/<option\b([^>]*)>(.*?)<\/option>/g)].filter(match=>/\bselected(?:=|\s|$)/.test(match[1])).map(match=>match[2]);
 assert.deepEqual(selected,['Event time','Event time','Nested value','Nested value']);
}
if(input.case==='aggregate_count'){
 assert.match(section('aggregate'),/<option value="count"/);assert.doesNotMatch(section('rolling'),/<option value="count"/);
}
if(input.case==='directions'){
 assert.match(section('sort'),/<option value="asc"/);assert.match(section('sort'),/<option value="desc"/);assert.doesNotMatch(section('sort'),/<option value="backward"/);
 assert.match(section('returns'),/<option value="backward"/);assert.match(section('returns'),/<option value="forward"/);assert.doesNotMatch(section('returns'),/<option value="asc"/);
}
if(input.case==='remove_fields')assert.equal((html.match(/Remove field/g)||[]).length,3);
if(input.case==='accessible_names'){
 assert.match(html,/<select aria-label="Lon"/);
 assert.match(section('source'),/<input aria-label="Mode"/);
 assert.match(section('source'),/<select aria-label="Calibration"/);
 assert.match(section('advanced'),/<input aria-label="Advanced Spec \/ Type"/);
 assert.doesNotMatch(section('advanced'),/aria-label="Type"/);
 assert.match(html,/<span>Lon<\/span>/);assert.match(section('source'),/<span>Calibration<\/span>/);
}
if(input.case==='text_review_settings'){
 assert.match(section('before'),/<details open=""><summary>Text settings<\/summary>/);
 assert.match(section('after'),/<details><summary>Text settings<\/summary>/);
 assert.match(section('after'),/<\/details><h3>Review text evidence<\/h3>/);
 for(const state of ['before','after'])assert.match(section(state),/value="revenue"/);
}
console.log(JSON.stringify({case:input.case,passed:true}));
