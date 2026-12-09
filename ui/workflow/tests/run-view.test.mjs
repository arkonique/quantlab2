import test from 'node:test';
import assert from 'node:assert/strict';
import {emptyGraph,createGate,createRunLoader,finiteDocument} from '../src/model.js';
import {executionEquivalent,runView,preferredOutput} from '../src/run-view.js';

const copy=value=>structuredClone(value);
function fixture(){
 const graph=emptyGraph();
 graph.nodes=[{id:'source',operation:'dataset',request:{dataset_id:'1'.repeat(32)}},{id:'plot',operation:'plot',request:{spec:{type:'globe',mappings:{lat:['latitude'],lon:['longitude']}}}}];
 graph.edges=[{from:{node:'source',port:'dataset'},to:{node:'plot',port:'plot_data'}}];
 graph.layout.nodes={source:{x:0,y:0},plot:{x:350,y:0}};
 const saved={graph,receipt:{graph_id:'2'.repeat(32),revision:3,receipt_hash:'a'.repeat(64)}};
 const receipt={id:'3'.repeat(32),graph_id:saved.receipt.graph_id,graph_revision:3,graph_receipt_hash:saved.receipt.receipt_hash,workflow_id:'4'.repeat(32),workflow_receipt_hash:'b'.repeat(64),status:'completed'};
 const workflow={id:receipt.workflow_id,receipt_hash:receipt.workflow_receipt_hash,status:'completed',steps:[{step_id:'source',status:'completed',output:{dataset_id:'1'.repeat(32)}},{step_id:'plot',status:'completed',output:{plot_id:'5'.repeat(32)}}]};
 return {graph,saved,run:{receipt,workflow,graph:copy(saved)}};
}

test('a verified terminal custom-node result is selected in the Data dock',()=>{
 const {graph,saved,run}=fixture();graph.nodes[1]={id:'plot',operation:'custom_node',request:{inputs:{value:0}}};saved.graph=copy(graph);run.graph=copy(saved);
 run.workflow.steps[1].output={kind:'custom_node',script_id:'6'.repeat(32),outputs_hash:'f'.repeat(64)};
 assert.deepEqual(preferredOutput(run),{nodeId:'plot',dock:'data'});
 run.receipt.status='failed';assert.equal(preferredOutput(run),null);
});

test('panning, zooming and moving nodes preserve displayed output but remain unsaved changes',()=>{
 const {graph,saved,run}=fixture(),changed=copy(graph),original=finiteDocument(graph);
 changed.layout.viewport={x:200,y:-70,zoom:.8};changed.layout.nodes.source={x:20,y:30};
 assert.equal(executionEquivalent(graph,changed),true);
 assert.notEqual(finiteDocument(changed),finiteDocument(saved.graph));
 assert.deepEqual(runView(changed,saved,run),{stale:false,layoutOnly:true,unsavedLayout:true,originRevision:3});
 assert.equal(finiteDocument(graph),original);
});

test('later saved layout revisions can display the exact earlier run without relabelling its origin',()=>{
 const {graph,saved,run}=fixture(),later=copy(saved);
 later.receipt.revision=4;later.receipt.receipt_hash='c'.repeat(64);later.graph.layout.viewport.y=300;
 assert.deepEqual(runView(later.graph,later,run),{stale:false,layoutOnly:true,unsavedLayout:false,originRevision:3});
 assert.equal(run.receipt.graph_revision,3);
 assert.equal(run.graph.receipt.receipt_hash,saved.receipt.receipt_hash);
});

test('requests, mappings, source clocks, edges and research metadata still mark outputs stale',()=>{
 const {graph,saved,run}=fixture();
 for(const mutate of [g=>g.nodes[0].request.dataset_id='6'.repeat(32),g=>g.nodes[1].request.spec.mappings.lat=['other'],g=>g.nodes[0].request.available_at='2025-01-01T00:00:00Z',g=>g.edges=[],g=>g.hypothesis='A different claim',g=>g.name='Renamed research',g=>g.project_id='7'.repeat(32),g=>g.nodes[0].label='New label']){
  const changed=copy(graph);mutate(changed);
  assert.equal(executionEquivalent(changed,graph),false);
  assert.equal(runView(changed,saved,run).stale,true);
 }
});

test('output viewing fails closed for mixed graph identities and unverified historical revisions',()=>{
 const {graph,saved,run}=fixture();
 for(const mutate of [r=>r.graph.receipt.graph_id='8'.repeat(32),r=>r.graph.receipt.revision=2,r=>r.graph.receipt.receipt_hash='d'.repeat(64)]){
  const mixed=copy(run);mutate(mixed);assert.equal(runView(graph,saved,mixed).stale,true);assert.equal(preferredOutput(mixed),null);
 }
 const other=copy(saved);other.receipt.graph_id='8'.repeat(32);assert.equal(runView(graph,other,run).stale,true);
 const old=copy(run);delete old.graph;assert.equal(runView(graph,saved,old).stale,false);
 const later=copy(saved);later.receipt.revision=4;assert.equal(runView(graph,later,old).stale,true);
});

test('execution comparison preserves array order and rejects invalid JSON without mutating graphs',()=>{
 const {graph,saved,run}=fixture(),reordered={layout:copy(graph.layout),edges:copy(graph.edges),nodes:copy(graph.nodes),project_id:null,hypothesis:'',name:graph.name,schema:graph.schema};
 assert.equal(executionEquivalent(graph,reordered),true);assert.equal(runView(reordered,saved,run).layoutOnly,false);
 const reversed=copy(graph);reversed.nodes.reverse();assert.equal(executionEquivalent(graph,reversed),false);
 const bad=copy(graph);bad.layout.viewport.zoom=NaN;assert.equal(executionEquivalent(graph,bad),false);
 assert.equal(executionEquivalent({},{}),false);
});

test('successful globe output is selected directly; failed runs never select a partial chart',()=>{
 const {run}=fixture();assert.deepEqual(preferredOutput(run),{nodeId:'plot',dock:'chart',plotId:'5'.repeat(32)});
 for(const mutate of [r=>r.receipt.status='failed',r=>r.workflow.status='failed',r=>r.workflow.steps[1].status='failed',r=>r.workflow.steps[1].output.plot_id='invalid']){
  const failed=copy(run);mutate(failed);assert.notEqual(preferredOutput(failed)?.dock,'chart');
 }
});

test('the final completed terminal plot wins and retained data is a fallback',()=>{
 const {run}=fixture();run.graph.graph.nodes.push({id:'second',operation:'plot',request:{}});
 run.graph.graph.edges.push({from:{node:'source',port:'dataset'},to:{node:'second',port:'plot_data'}});
 run.workflow.steps.push({step_id:'second',status:'completed',output:{plot_id:'6'.repeat(32)}});
 assert.equal(preferredOutput(run).nodeId,'second');
 const {run:data}=fixture();data.workflow.steps.pop();assert.deepEqual(preferredOutput(data),{nodeId:'source',dock:'data'});
});

test('run loading retrieves the exact historical graph before committing output',async()=>{
 const {saved,run}=fixture(),calls=[],commits=[];
 const loader=createRunLoader({gate:createGate(),fetchReceipt:async id=>{calls.push(id);return copy(run.receipt);},fetchWorkflow:async id=>{calls.push(id);return copy(run.workflow);},fetchGraph:async receipt=>{calls.push([receipt.graph_id,receipt.graph_revision]);return copy(saved);},onCommit:value=>commits.push(value)});
 const loaded=await loader.open(run.receipt.id);
 assert.deepEqual(calls,[run.receipt.id,run.receipt.workflow_id,[run.receipt.graph_id,3]]);assert.equal(commits.length,1);assert.deepEqual(loaded.graph,saved);
});

test('a mixed revision, receipt or workflow never replaces the last verified run',async()=>{
 const {saved,run}=fixture();
 for(const mutate of [f=>f.graph.receipt.graph_id='8'.repeat(32),f=>f.graph.receipt.revision=4,f=>f.graph.receipt.receipt_hash='d'.repeat(64),f=>f.workflow.id='9'.repeat(32),f=>f.workflow.receipt_hash='e'.repeat(64),f=>f.workflow.status='failed',f=>f.receipt.id='0'.repeat(32)]){
  const values={graph:copy(saved),workflow:copy(run.workflow),receipt:copy(run.receipt)},commits=[],errors=[];mutate(values);
  const loader=createRunLoader({gate:createGate(),fetchReceipt:async()=>values.receipt,fetchWorkflow:async()=>values.workflow,fetchGraph:async()=>values.graph,onCommit:value=>commits.push(value),onError:error=>errors.push(error)});
  assert.equal(await loader.open(run.receipt.id),null);assert.equal(commits.length,0);assert.equal(errors.length,1);assert.match(errors[0].message,/do not match/);
 }
});

test('late historical graph responses cannot overwrite a newer explicit run selection',async()=>{
 const {saved,run}=fixture(),commits=[];let finishOld;
 const recent=copy(run);recent.receipt.id='7'.repeat(32);
 const loader=createRunLoader({gate:createGate(),fetchReceipt:async id=>id===run.receipt.id?copy(run.receipt):copy(recent.receipt),fetchWorkflow:async()=>copy(run.workflow),fetchGraph:receipt=>receipt.id===run.receipt.id?new Promise(resolve=>finishOld=resolve):Promise.resolve(copy(saved)),onCommit:value=>commits.push(value)});
 const old=loader.open(run.receipt.id);await Promise.resolve();await Promise.resolve();
 assert.equal(typeof finishOld,'function');await loader.open(recent.receipt.id);finishOld(copy(saved));assert.equal(await old,null);
 assert.deepEqual(commits.map(value=>value.receipt.id),[recent.receipt.id]);
});
