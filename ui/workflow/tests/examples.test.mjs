import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {build} from '../node_modules/esbuild/lib/main.js';
import {emptyGraph,createNode,enableResearchBinding,researchModeSelection,RETROSPECTIVE_METHODS,BUILTINS,addEdge} from '../src/model.js';
import {inputPorts} from '../src/ports.js';
import {buildLibrary} from '../src/library.js';
import {studyList,installStudy,openInstalledStudy,studyReturnDraft} from '../src/examples.js';

const graphId='1'.repeat(32),datasetId='2'.repeat(32),projectId='3'.repeat(32);
const study={id:'a_real_study',name:'Retained <study>',question:'Does A predict B?',install_mode:'bundled_retained',
 sources:[{source_id:'provider',name:'Official source',role:'Observation',clock_note:'Publication time unknown.'}],
 limitations:['Retrospective association; not a tradable backtest.'],requirements:['Use the retained inputs.']};
function installed(){return {example_id:study.id,graph:{receipt:{graph_id:graphId,revision:1,receipt_hash:'a'.repeat(64)},graph:emptyGraph()},project:{project_id:projectId},datasets:[{id:datasetId}],warnings:[]};}

test('study descriptions remain dynamic and malformed source/note lists fail safely',()=>{
 const value={examples:[study,{...study,id:'another_study',name:'A different question'}]},before=structuredClone(value),list=studyList(value);
 assert.equal(list[1].name,'A different question');list[0].sources[0].role='changed';assert.deepEqual(value,before);
 for(const value of [{},{examples:[study,study]},{examples:[{...study,id:'../private'}]},{examples:[{...study,limitations:[{text:'bad'}]}]},{examples:[{...study,sources:[{name:{bad:1}}]}]}])assert.throws(()=>studyList(value));
});

test('study installation sends only the explicit local install request and verifies identities',async()=>{
 const calls=[],response=installed(),value=await installStudy(async(...args)=>{calls.push(args);return response;},study.id);
 assert.equal(value,response);assert.deepEqual(calls,[['/api/research/examples/a_real_study/install',{}]]);
 for(const mutate of [v=>v.example_id='another',v=>v.graph.receipt.graph_id='x',v=>v.graph.receipt.receipt_hash='bad',v=>v.graph.graph.nodes=[{id:'bad'}],v=>v.datasets[0].id='external',v=>v.project.project_id='bad']){
  const value=installed();mutate(value);await assert.rejects(installStudy(async()=>value,study.id));
 }
 await assert.rejects(installStudy(()=>assert.fail('No request for an invalid ID'),'../private'));
});

test('a multi-workflow study verifies every companion while opening only the chosen primary graph',async()=>{
 const response=installed(),companion={...structuredClone(response.graph),receipt:{...response.graph.receipt,graph_id:'6'.repeat(32)}};
 response.graphs=[response.graph,companion];let opened=[];
 const value=await openInstalledStudy({api:async()=>response,studyId:study.id,preserve:()=>{},refresh:async()=>{},open:async id=>{opened.push(id);return response.graph;},isCurrent:()=>true});
 assert.equal(value.graphs.length,2);assert.deepEqual(opened,[graphId]);
 for(const graphs of [[],[companion],[response.graph,response.graph],[response.graph,{...companion,receipt:{...companion.receipt,receipt_hash:'bad'}}]])await assert.rejects(installStudy(async()=>({...response,graphs}),study.id));
 const listing=studyList({examples:[{...study,workflow_names:['Attribution','Forecast','Text review']}]});assert.equal(listing[0].workflow_names.length,3);
 assert.throws(()=>studyList({examples:[{...study,workflow_names:[{name:'bad'}]}]}));
});

test('explicit install preserves the previous draft before opening, without executing the graph',async()=>{
 const sequence=[];
 const result=await openInstalledStudy({api:async(path,body)=>{sequence.push(['install',path,body]);return installed();},studyId:study.id,
  preserve:()=>sequence.push(['preserve']),refresh:async()=>sequence.push(['refresh']),open:async id=>{sequence.push(['open',id]);return {graph:{}};},isCurrent:()=>true});
 assert.equal(result.example_id,study.id);
 assert.deepEqual(sequence,[['install','/api/research/examples/a_real_study/install',{}],['preserve'],['refresh'],['open',graphId]]);
 assert.ok(sequence.every(([action])=>!['run','fetch','publish'].includes(action)));
});

test('stale install/refresh completions cannot replace a newer canvas or clear its draft',async()=>{
 let current=false,mutations=0;
 const options={api:async()=>installed(),studyId:study.id,preserve:()=>mutations++,refresh:async()=>{},open:()=>assert.fail('Stale install must not open'),isCurrent:()=>current};
 assert.equal(await openInstalledStudy(options),null);assert.equal(mutations,0);
 current=true;options.refresh=async()=>{current=false;};assert.equal(await openInstalledStudy(options),null);assert.equal(mutations,1);
 current=true;options.refresh=async()=>{};options.open=async()=>undefined;assert.equal(await openInstalledStudy(options),null);
 options.open=async()=>null;await assert.rejects(openInstalledStudy(options),/installed but could not be opened/);
});

test('an unsaved new graph and a saved graph draft remain exact independent return snapshots',()=>{
 for(const saved of [null,{receipt:{graph_id:graphId,revision:1,receipt_hash:'a'.repeat(64)},graph:emptyGraph()}]){
  const graph=createNode(emptyGraph(),'dataset',{dataset_id:datasetId},'My unsaved choice').graph;graph.hypothesis='Do not lose this';
  const state={graph,saved,run:{receipt:{id:'4'.repeat(32)}},selected:graph.nodes[0].id,runs:[{id:'4'.repeat(32)}]},before=structuredClone(state),snapshot=studyReturnDraft(state);
  graph.nodes[0].request.dataset_id='different';state.runs.length=0;
  assert.deepEqual(snapshot,before);snapshot.graph.name='Restored editable copy';assert.notEqual(graph.name,snapshot.graph.name);
 }
});

test('observation join is a distinct retrospective tool with both data sockets and exact key defaults',()=>{
 const item=buildLibrary([],[]).find(item=>item.id==='observation_join');
 assert.equal(item.path[1],'Retrospective observation joins');assert.deepEqual(item.request.operations,[{op:'observation_join',dataset_id:null,keys:['event_time'],prefix:'shipping',how:'inner'}]);
 const left=createNode(emptyGraph(),'dataset',{dataset_id:datasetId}),right=createNode(left.graph,'dataset',{dataset_id:'5'.repeat(32)}),join=createNode(right.graph,'prepare',item.request);
 assert.deepEqual(inputPorts(join.graph.nodes.at(-1),{}).map(port=>port.port),['dataset_id','operations.0.dataset_id']);
 let graph=addEdge(join.graph,{from:{node:left.nodeId,port:'dataset'},to:{node:join.nodeId,port:'dataset_id'}});
 graph=addEdge(graph,{from:{node:right.nodeId,port:'dataset'},to:{node:join.nodeId,port:'operations.0.dataset_id'}});assert.equal(graph.edges.length,2);
 assert.equal(BUILTINS.find(item=>item.id==='asof').request.operations[0].op,'asof_join');
});

test('frozen prediction retains learned coefficients but removes sample observations and does not opt into retrospective mode',()=>{
 const value={method:'linear_prediction',params:{coefficients:[1,2],factors:[[3]],y:[7],intercept:true}},before=structuredClone(value),bound=enableResearchBinding(value);
 assert.deepEqual(bound.params,{coefficients:[1,2],intercept:true});assert.deepEqual(bound.research_selection,{dataset_id:null});assert.deepEqual(value,before);
 assert.deepEqual([...RETROSPECTIVE_METHODS],['factor','factor_model','linear_prediction','nested_research']);
});

test('explicit retrospective selection removes an incompatible cutoff without inventing source clocks',()=>{
 const request={method:'factor_model',research_selection:{dataset_id:datasetId,as_of:'2026-12-01T00:00:00Z',feature_available_field:['published'],target_available_field:['known']}},before=structuredClone(request),retrospective=researchModeSelection(request,'retrospective');
 assert.equal(retrospective.analysis_mode,'retrospective');assert.equal(Object.hasOwn(retrospective,'as_of'),false);
 assert.deepEqual(retrospective.feature_available_field,['published']);assert.deepEqual(retrospective.target_available_field,['known']);assert.deepEqual(request,before);
 assert.equal(researchModeSelection(request,'strict').as_of,request.research_selection.as_of);
 assert.throws(()=>researchModeSelection({method:'execution_backtest'},'retrospective'));
});

const source=`import React from 'react';import {renderToStaticMarkup} from 'react-dom/server';import {StudyPreview} from './src/examples.jsx';import {ResearchFields,ObservationJoinFields} from './src/forms.jsx';export {StudyPreview};export const render=(element)=>renderToStaticMarkup(element);export const form=(request)=>renderToStaticMarkup(React.createElement(ResearchFields,{request,fields:[],onChange:()=>{}}));export const join=(request)=>renderToStaticMarkup(React.createElement(ObservationJoinFields,{request,fields:[{path:['event_time'],label:'Event time'},{path:['nested','value'],label:'Nested value'}],onChange:()=>{}}));`;
const compiled=await build({stdin:{contents:source,resolveDir:new URL('..',import.meta.url).pathname.replace(/^\/([A-Za-z]:)/,'$1'),loader:'js'},bundle:true,write:false,platform:'node',format:'cjs',loader:{'.css':'empty'},logLevel:'silent'}),target={exports:{}};
new Function('require','module','exports',compiled.outputFiles[0].text)(createRequire(import.meta.url),target,target.exports);
const ui=target.exports;
function buttons(element){if(!element||typeof element!=='object')return [];const children=element.props?.children;return [...(element.type==='button'?[element]:[]),...(Array.isArray(children)?children:[children]).flatMap(buttons)];}

test('the study preview escapes content and requires an explicit button click before installation',()=>{
 const chosen=[],element=ui.StudyPreview({study,onInstall:value=>chosen.push(value)}),markup=ui.render(element);
 assert.equal(chosen.length,0);assert.match(markup,/Retained &lt;study&gt;/);assert.match(markup,/Publication time unknown/);assert.match(markup,/Run is a separate action/);assert.doesNotMatch(markup,/<study>|textarea|type="password"/);
 const install=buttons(element).find(button=>button.props.children==='Install & open study');assert.ok(install);install.props.onClick();assert.equal(chosen[0],study);
 assert.equal(buttons(ui.StudyPreview({study,busy:true,onInstall:()=>{}}))[0].props.disabled,true);
 assert.equal(buttons(ui.StudyPreview({study:{...study,available:false},onInstall:()=>{}}))[0].props.disabled,true);
 const companions=ui.render(ui.StudyPreview({study:{...study,workflow_names:['Attribution','Forecast','Text review']},onInstall:()=>{}}));
 assert.match(companions,/<h4>Workflows<\/h4><ol><li>Attribution<\/li><li>Forecast<\/li><li>Text review<\/li><\/ol>/);assert.match(companions,/Open companion workflows from Saved graphs/);
});

test('research mode defaults to strict and is only offered by supported fit/evaluation methods',()=>{
 for(const method of ['factor','factor_model','linear_prediction','nested_research']){
  const strict=ui.form({method,research_selection:{}}),retro=ui.form({method,research_selection:{analysis_mode:'retrospective'}});
  assert.match(strict,/<select aria-label="Analysis mode"/);assert.match(strict,/<option value="strict" selected="">/);assert.match(strict,/Unknown or late clocks remain ineligible/);
  assert.match(retro,/<option value="retrospective" selected="">/);assert.match(retro,/not evidence of an executable historical strategy/);
  assert.match(retro,/aria-label="Observation time"/);assert.doesNotMatch(retro,/aria-label="Feature known at"|aria-label="Target known at"|Scoring cutoff/);
  if(method==='nested_research')assert.match(retro,/aria-label="Label maturity time"/);else assert.doesNotMatch(retro,/aria-label="Label maturity time"/);
 }
 for(const method of ['execution_backtest','purged_cv'])assert.doesNotMatch(ui.form({method,research_selection:{}}),/Analysis mode/);
});

test('guided observation join exposes exact top-level keys, namespace and join policy without a JSON editor',()=>{
 const markup=ui.join({dataset_id:null,operations:[{op:'observation_join',dataset_id:null,keys:['event_time'],prefix:'shipping',how:'inner'}]});
 assert.match(markup,/aria-label="Exact match keys" multiple=""/);assert.match(markup,/<option value="event_time" selected="">/);assert.doesNotMatch(markup,/Nested value|textarea/);
 assert.match(markup,/aria-label="Right-side namespace"/);assert.match(markup,/value="shipping"/);assert.match(markup,/aria-label="Keep observations"/);assert.match(markup,/does not establish that either source was available/);
});
