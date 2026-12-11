import fs from 'node:fs';
import assert from 'node:assert/strict';
import * as m from './ui/workflow/src/model.js';
import {modelSeries,diagnosticRows} from './ui/workflow/src/results.js';
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const copy=x=>structuredClone(x);
const node=(id,operation,request={})=>({id,operation,request});
const graph=(...nodes)=>({...m.emptyGraph(),nodes});
const edge=(source,target,sourceHandle='dataset',targetHandle='dataset_id')=>({source,target,sourceHandle,targetHandle});
const typed={from:{type:'dataset'},to:{type:'dataset_id'}};
const cases={
 project_context(){
  const g=m.emptyGraph();g.name='Retained research';g.hypothesis='Original test';
  const saved={graph:copy(g),receipt:{graph_id:'1'.repeat(32),revision:1,receipt_hash:'a'.repeat(64)}};
  const run={receipt:{id:'2'.repeat(32),graph_id:saved.receipt.graph_id,graph_revision:1,graph_receipt_hash:saved.receipt.receipt_hash,receipt_hash:'b'.repeat(64),workflow_id:'3'.repeat(32),workflow_receipt_hash:'c'.repeat(64),status:'completed',node_id:null},workflow:{id:'3'.repeat(32),receipt_hash:'c'.repeat(64),status:'completed'}};
  const original=copy({g,saved,run}),fresh=m.projectDraft(g,saved,run);
  assert.deepEqual(fresh.body.artifacts,[{kind:'workflow',id:run.workflow.id,label:fresh.evidence.label}]);assert.equal(fresh.evidence.stale,false);
  assert.match(fresh.body.notes,new RegExp(run.receipt.id));assert.match(fresh.body.notes,new RegExp(run.receipt.graph_receipt_hash));assert.match(fresh.body.notes,new RegExp(run.workflow.receipt_hash));
  const edited={...g,hypothesis:'New untested hypothesis'},prior=m.projectDraft(edited,saved,run);
  assert.equal(prior.body.hypothesis,edited.hypothesis);assert.equal(prior.evidence.stale,true);assert.match(prior.body.artifacts[0].label,/prior output/);assert.match(prior.body.notes,/have not been tested by these outputs/);
  const later=copy(saved);later.receipt.revision=2;later.receipt.receipt_hash='d'.repeat(64);assert.equal(m.projectDraft(g,later,run).evidence.stale,true);
  for(const mutate of [r=>r.workflow.id='4'.repeat(32),r=>r.workflow.receipt_hash='f'.repeat(64),r=>r.receipt.graph_id='5'.repeat(32),r=>r.workflow.status='failed',r=>r.receipt.graph_receipt_hash='f'.repeat(64)]){const mixed=copy(run);mutate(mixed);assert.throws(()=>m.projectDraft(g,saved,mixed),/Reopen the verified run/);}
  const draft=m.projectDraft(edited,null,null);assert.deepEqual(draft.body.artifacts,[]);assert.equal(draft.evidence,null);assert.match(draft.body.notes,/no execution linked/);
  assert.deepEqual({g,saved,run},original);
 },
 placement(){
  const origin={x:514.69,y:181.84},original=m.emptyGraph(),before=copy(origin);
  let current=original;
  const dimensions={};
  for(const operation of ['fetch','plot','model','prepare','dataset','script']){
   const position=m.availablePosition(current,origin,dimensions);
   const result=m.createNode(current,operation,{},operation,position);
   current=result.graph;dimensions[result.nodeId]={width:245,height:260};
  }
  assert.equal(new Set(current.nodes.map(n=>n.operation)).size,6);
  assert.deepEqual(current.layout.nodes.fetch_1,origin);
  const rectangles=current.nodes.map(n=>({...current.layout.nodes[n.id],...dimensions[n.id]}));
  for(let i=0;i<rectangles.length;i++)for(let j=0;j<i;j++){
   const a=rectangles[i],b=rectangles[j];
   assert.ok(a.x+a.width+28<=b.x||b.x+b.width+28<=a.x||a.y+a.height+28<=b.y||b.y+b.height+28<=a.y,'New nodes must not overlap earlier cards.');
  }
  assert.deepEqual(original,m.emptyGraph());assert.deepEqual(origin,before);
  const first=m.createNode(original,'fetch',{},'',origin).graph;
  const tall=m.availablePosition(first,{x:origin.x,y:origin.y+400},{fetch_1:{width:245,height:900}});
  assert.ok(tall.x+245+28<=origin.x||origin.x+245+28<=tall.x||tall.y+260+28<=origin.y||origin.y+900+28<=tall.y);
  const free={x:4000,y:-3000};assert.deepEqual(m.availablePosition(current,free),free);
  assert.throws(()=>m.availablePosition(current,{x:NaN,y:0}));
 },
 async run_selection(){
  const deferred=()=>{let resolve;const promise=new Promise(done=>resolve=done);return {promise,resolve};};
  const old=deferred(),recent=deferred(),commits=[],started=[];
  const loader=m.createRunLoader({gate:m.createGate(),fetchReceipt:async id=>({id,workflow_id:id==='old'?'seven':'one'}),fetchWorkflow:id=>id==='seven'?old.promise:recent.promise,onStart:id=>started.push(id),onCommit:value=>commits.push(value)});
  const expectedIntent=loader.intent();const automatic=loader.open('new',{automatic:true,expectedIntent});await Promise.resolve();
  const manual=loader.open('old');await Promise.resolve();old.resolve({id:'seven',steps:Array(7).fill('completed')});await manual;
  recent.resolve({id:'one',steps:['completed']});await automatic;
  assert.equal(commits.length,1);assert.equal(commits[0].receipt.id,'old');assert.equal(commits[0].workflow.id,'seven');assert.equal(commits[0].workflow.steps.length,7);
  assert.equal(await loader.open('new',{automatic:true,expectedIntent}),null);assert.equal(started.length,2);
  const payloads=[];const direct=m.createRunLoader({gate:m.createGate(),fetchReceipt:async id=>({id,workflow_id:id+'-workflow'}),fetchWorkflow:async id=>({id}),onCommit:x=>payloads.push(x)});
  await direct.open('first');await direct.open('second');assert.deepEqual(payloads.map(x=>[x.receipt.id,x.workflow.id]),[['first','first-workflow'],['second','second-workflow']]);
 },
 free_sources(){const rows=[{id:'free',status:'implemented',free_tier:true},{id:'paid',status:'implemented',free_tier:false},{id:'byo',status:'configurable',free_tier:null},{id:'candidate',status:'candidate',free_tier:true}];assert.deepEqual(m.eligibleSources(rows).map(x=>x.id),['free','byo']);assert.deepEqual(m.eligibleSources(rows,true).map(x=>x.id),['free','paid','byo']);},
 scalar(){
  assert.equal(m.parseScalar('number',''),null);assert.equal(m.parseScalar('number','  '),null);
  assert.equal(m.parseScalar('integer',null),null);assert.equal(m.parseScalar('number','0'),0);
  assert.equal(m.parseScalar('number','-2.5'),-2.5);assert.equal(m.parseScalar('integer','12'),12);
  assert.equal(m.parseScalar('boolean',false),false);assert.equal(m.parseScalar('boolean',true),true);
  assert.equal(m.parseScalar('string','00123'),'00123');
  for(const value of ['NaN','Infinity','-Infinity','1e309',true])assert.throws(()=>m.parseScalar('number',value));
  assert.throws(()=>m.parseScalar('integer','1.5'));assert.throws(()=>m.parseScalar('boolean','false'));
  assert.equal(m.formType(null),'null');assert.equal(m.formType([1]),'array');assert.equal(m.formType(false),'boolean');
 },
 finite(){
  assert.equal(JSON.parse(m.finiteDocument({zero:0,enabled:false,code:'001'})).code,'001');
  for(const value of [NaN,Infinity,-Infinity,undefined,()=>{},1n])assert.throws(()=>m.finiteDocument({value}));
  const circular={};circular.self=circular;assert.throws(()=>m.finiteDocument(circular));
  let deep={};for(let i=0;i<45;i++)deep={next:deep};assert.throws(()=>m.finiteDocument(deep));
  assert.throws(()=>m.finiteDocument('🧪',5));assert.equal(m.finiteDocument('🧪',6),'"🧪"');
  const shared={value:1};assert.doesNotThrow(()=>m.finiteDocument({a:shared,b:shared}));
  assert.throws(()=>m.finiteDocument(JSON.parse('{"__proto__":{"polluted":true}}')));
 },
 paths(){
  const original={dataset_ids:[null],params:{enabled:false},nested:{value:1}};
  const next=m.setAtPath(original,'dataset_ids.0','001');assert.equal(next.dataset_ids[0],'001');assert.equal(original.dataset_ids[0],null);
  const added=m.setAtPath(next,['params','weights'],[.2,.8]);added.params.weights[0]=9;assert.equal(next.params.weights,undefined);
  assert.equal(m.getAtPath(original,'nested.value'),1);assert.equal(m.getAtPath(original,'missing.field'),undefined);
  assert.throws(()=>m.setAtPath({params:2},'params.rate',.1));
  for(const path of ['__proto__.polluted','params.constructor.x',['params','prototype','x']]){
   assert.throws(()=>m.setAtPath({},path,true));assert.throws(()=>m.getAtPath({},path));
  }
  assert.equal({}.polluted,undefined);
 },
 defaults(){
  const source={id:'fixture_source',sample_params:{mode:'query',fields:['001'],limit:2},credentials:{api_key:'SYNTHETIC-PRIVATE'}};
  const a=m.defaultsForSource(source);assert.deepEqual(a,{source_id:'fixture_source',params:source.sample_params});
  a.params.fields.push('other');assert.deepEqual(source.sample_params.fields,['001']);assert.equal(a.credentials,undefined);
  const method={id:'pricing',sample_params:{spot:100,option:'call'}};const b=m.defaultsForMethod(method);
  b.params.spot=200;assert.equal(method.sample_params.spot,100);assert.equal(b.hypothesis,'');
 },
 market_binding(){
  for(const method of m.DATA_METHODS){const original={method,params:{prices:[1],returns:[2],series:[3],observations:[4],quotes:[{}],holdout_expiries:[1],confidence:.95,intercept:false}};
   const actual=m.enableDataBinding(original);for(const key of ['prices','returns','series','observations','quotes','holdout_expiries'])assert.equal(actual.params[key],undefined);
   assert.equal(actual.dataset_id,null);assert.equal(actual.params.confidence,.95);assert.equal(actual.params.intercept,false);assert.ok(original.params.prices);
  }
  assert.throws(()=>m.enableDataBinding({method:'pricing',params:{spot:100}}));
 },
 remove_nodes(){
  let g=graph(node('source','dataset'),node('model','model'),node('plot','plot'));g.layout.nodes={source:{x:1,y:2},model:{x:3,y:4},plot:{x:5,y:6}};
  g.edges=[{from:{node:'source',port:'dataset'},to:{node:'model',port:'dataset_id'}}];const next=m.removeNodes(g,['source']);
  assert.deepEqual(Object.keys(next.layout.nodes),['model','plot']);assert.equal(next.edges.length,0);assert.equal(g.nodes.length,3);assert.ok(g.layout.nodes.source);
 },
 native_results(){
  let result=modelSeries({result:{curve:[0,null,2,3],bools:[true,false]}});assert.equal(result.length,1);assert.deepEqual(result[0].y,[0,null,2,3]);assert.equal(result[0].missing,1);assert.match(result[0].axis,/ordinal/);
  const times=['2024-01-01T00:00:00Z','2024-01-02T00:00:00Z'];result=modelSeries({data_binding:{timestamps:times},result:{curve:[1,2]}});assert.deepEqual(result[0].x,[0,1]);assert.match(result[0].axis,/ordinal/);
  result=modelSeries({data_binding:{timestamps:times},result:{curve:[1,2,3]}});assert.deepEqual(result[0].x,[0,1,2]);assert.match(result[0].axis,/ordinal/);
  result=modelSeries({result:{curve:Array.from({length:10000},(_,i)=>i)}},100);assert.equal(result[0].examined,100);assert.equal(result[0].x.at(-1),9999);assert.equal(result[0].total,10000);
  result=modelSeries({result:{rows:[{event_time:times[0],value:3},{event_time:times[1],value:4}]}});assert.deepEqual(result[0].x,times);assert.deepEqual(result[0].y,[3,4]);
  assert.ok(diagnosticRows({result:{diagnostics:{accepted:false}},warnings:['Unknown publication']}).some(row=>row.value===false));
 },
 research(){
  const arrays={factor:{x:[1,2],y:[2,3]},factor_model:{factors:[[1]],y:[2]},nested_research:{features:[[1]],targets:[2],label_end:[3],feature_available_indices:[0]},purged_cv:{label_start:[0],label_end:[1]},execution_backtest:{prices:[[1]],volumes:[[10]],target_weights:[[.5]],availability_indices:[0],split_ratios:[[1]],dividends:[[0]],tradable:[[true]],quote_age:[[0]]}};
  for(const [method,samples]of Object.entries(arrays)){
   const original={method,params:{...samples,commission_bps:2,intercept:false},dataset_id:'a'.repeat(32),research_selection:{feature_fields:[['feature']]}};
   const result=m.enableResearchBinding(original);
   for(const key of Object.keys(samples))assert.equal(result.params[key],undefined,method+':'+key);
   assert.equal(result.params.commission_bps,2);assert.equal(result.params.intercept,false);
   assert.equal(result.dataset_id,undefined);assert.equal(result.research_selection.dataset_id,null);
   assert.deepEqual(result.research_selection.feature_fields,[['feature']]);assert.ok(Object.keys(original.params).length>2);
  }
  assert.throws(()=>m.enableResearchBinding({method:'pricing',params:{spot:100}}));
 },
 review(){
  const reviewed={action:'publish',preview_id:'a'.repeat(32),preview_hash:'b'.repeat(64)};
  assert.equal(m.hasReviewedPublication(reviewed),true);
  for(const changed of [{action:'preview'},{preview_id:{$ref:'fresh.preview_id'}},{preview_hash:'b'.repeat(63)},{preview_id:''}])assert.equal(m.hasReviewedPublication({...reviewed,...changed}),false);
  const g=graph(node('source','dataset',{dataset_id:'c'.repeat(32)}),node('review','text_features',reviewed));
  for(const port of ['preview_id','preview_hash','dataset_ids.0','numbers.0.value'])assert.throws(()=>m.addEdge(g,edge('source','review','dataset',port),typed));
 },
 types(){
  assert.equal(m.compatible('dataset','dataset_id'),true);assert.equal(m.compatible('dataset','plot_data'),true);
  assert.equal(m.compatible({type:'dataset'},{type:'dataset'}),true);assert.equal(m.compatible('integer','number'),true);
  assert.equal(m.compatible('sha256','dataset_id'),false);assert.equal(m.compatible('json','number'),false);
  assert.equal(m.compatible('number','integer'),false);assert.equal(m.compatible(null,'number'),false);
 },
 edges(){
  const g=graph(node('source','dataset',{dataset_id:'a'.repeat(32)}),node('prep','prepare',{dataset_id:null}));
  const next=m.addEdge(g,edge('source','prep'),typed);assert.equal(g.edges.length,0);assert.equal(next.edges.length,1);
  assert.deepEqual(next.edges[0],{from:{node:'source',port:'dataset'},to:{node:'prep',port:'dataset_id'}});
  assert.equal(m.isConnected(next,'prep','dataset_id'),true);
  assert.throws(()=>m.addEdge(next,edge('source','prep'),typed));
  assert.throws(()=>m.addEdge(g,edge('source','source'),typed));
  assert.throws(()=>m.addEdge(g,edge('missing','prep'),typed));
  assert.throws(()=>m.addEdge(g,edge('source','prep'),{from:'sha256',to:'dataset_id'}));
  const literal=copy(g);literal.nodes[1].request.dataset_id='b'.repeat(32);assert.throws(()=>m.addEdge(literal,edge('source','prep'),typed));
  assert.throws(()=>m.addEdge(next,edge('prep','source','dataset','new_input'),typed));
 },
 composite(){
  const g=graph(node('source','dataset',{dataset_id:'a'.repeat(32)}),node('plot','plot',{spec:{dataset_id:null,records_hash:null,raw_hash:null}}));
  const wire=edge('source','plot','dataset','plot_data');const next=m.addEdge(g,wire,{from:'dataset',to:'dataset'});
  assert.equal(next.edges.length,1);assert.equal(next.edges[0].to.port,'plot_data');
  assert.deepEqual(next.nodes[1].request,g.nodes[1].request);
  for(const field of ['dataset_id','records_hash','raw_hash']){
   const literal=copy(g);literal.nodes[1].request.spec[field]='c'.repeat(field==='dataset_id'?32:64);
   assert.throws(()=>m.addEdge(literal,wire,{from:'dataset',to:'dataset'}));
   const individual=edge('source','plot',field==='dataset_id'?'dataset_id':'records_hash','spec.'+field);
   const types={from:field==='dataset_id'?'dataset_id':'sha256',to:field==='dataset_id'?'dataset_id':'sha256'};
   assert.throws(()=>m.addEdge(next,individual,types));
   const first=m.addEdge(g,individual,types);assert.throws(()=>m.addEdge(first,wire,{from:'dataset',to:'dataset'}));
  }
 },
 result_path(){
  const g=graph(node('model','model',{method:'factor',params:{}}),node('next','model',{method:'pricing',params:{}}));
  const path=['metrics','value'];const c={from:{node:'model',port:'result',path},to:{node:'next',port:'params.rate'}};
  const next=m.addEdge(g,c,{from:'json',to:'json'});assert.deepEqual(next.edges[0].from.path,['metrics','value']);
  path[0]='changed';assert.deepEqual(next.edges[0].from.path,['metrics','value']);
  assert.throws(()=>m.addEdge(g,{...c,from:{...c.from,path:['__proto__']}},{from:'json',to:'json'}));
  for(const invalid of [Array(17).fill('nested'),[-1],[.5],[200001],[NaN],[Infinity],['invalid-name']])
   assert.throws(()=>m.addEdge(g,{...c,from:{...c.from,path:invalid}},{from:'json',to:'json'}));
  const datasets=graph(node('source','dataset',{dataset_id:'a'.repeat(32)}),node('prep','prepare',{dataset_id:null}));
  assert.throws(()=>m.addEdge(datasets,{from:{node:'source',port:'dataset',path:['id']},to:{node:'prep',port:'dataset_id'}},typed));
 },
 history(){
  const h=m.createHistory({value:0,nested:{x:1}},2);const initial=h.current();initial.nested.x=9;assert.equal(h.current().nested.x,1);
  h.commit({value:0,nested:{x:1}});assert.equal(h.canUndo(),false);
  h.commit({value:1});h.commit({value:2});h.commit({value:3});
  assert.equal(h.undo().value,2);assert.equal(h.undo().value,1);assert.equal(h.canUndo(),false);
  assert.equal(h.redo().value,2);assert.equal(h.canRedo(),true);h.commit({value:4});assert.equal(h.canRedo(),false);
  const returned=h.current();returned.value=50;assert.equal(h.current().value,4);
  h.reset({value:9});assert.equal(h.canUndo(),false);assert.equal(h.canRedo(),false);assert.equal(h.current().value,9);
 },
 async gate(){
  const gate=m.createGate(),first=gate.next('fields'),run=gate.next('run'),second=gate.next('fields');
  assert.equal(gate.isCurrent(first),false);assert.equal(gate.isCurrent(second),true);assert.equal(gate.isCurrent(run),true);
  const published=[];let oldResolve,newResolve;
  const oldPromise=new Promise(r=>oldResolve=r),newPromise=new Promise(r=>newResolve=r);
  const oldToken=gate.next('load'),newToken=gate.next('load');
  const oldCompletion=oldPromise.then(v=>{if(gate.isCurrent(oldToken))published.push(v);});
  const newCompletion=newPromise.then(v=>{if(gate.isCurrent(newToken))published.push(v);});
  newResolve('new');await newCompletion;oldResolve('old');await oldCompletion;assert.deepEqual(published,['new']);
  gate.invalidate();assert.equal(gate.isCurrent(second),false);assert.equal(gate.isCurrent(run),false);assert.equal(gate.isCurrent(gate.next('run')),true);
 },
 documents(){
  const g=graph(node('incomplete','prepare',{dataset_id:null,operations:[]}));assert.deepEqual(m.validateGraphDocument(g),g);
  const safe=m.validateGraphDocument(g);safe.nodes[0].request.dataset_id='changed';assert.equal(g.nodes[0].request.dataset_id,null);
  const invalid=[{...g,schema:'other'},graph(node('bad-id','dataset',{})),graph(node('dup','dataset',{}),node('dup','dataset',{})),graph(node('ref','prepare',{dataset_id:{$ref:'source.id'}})),{...g,edges:[{from:{node:'missing',port:'dataset'},to:{node:'incomplete',port:'dataset_id'}}]}];
  for(const value of invalid)assert.throws(()=>m.validateGraphDocument(value));
  assert.throws(()=>m.validateGraphDocument(graph(...Array.from({length:m.MAX_NODES+1},(_,i)=>node('n'+i,'dataset',{})))));
 },
 nodes(){
  let g=m.emptyGraph();const original=copy(g);const request={dataset_id:null};const added=m.createNode(g,'dataset',request,'Saved table',{x:-10,y:20});
  assert.deepEqual(g,original);request.dataset_id='changed';assert.equal(added.graph.nodes[0].request.dataset_id,null);
  assert.deepEqual(added.graph.layout.nodes[added.nodeId],{x:-10,y:20});g=added.graph;
  assert.notEqual(m.uniqueId(g,'dataset'),added.nodeId);
  while(g.nodes.length<m.MAX_NODES)g=m.createNode(g,'dataset',{dataset_id:null}).graph;
  assert.throws(()=>m.createNode(g,'dataset',{}));
 },
 builtins(){
  const find=id=>m.BUILTINS.find(x=>x.id===id);
  assert.equal(find('rolling').request.operations[0].lag,1);assert.equal(find('returns').request.operations[0].direction,'backward');
  assert.equal(find('ndvi').request.params.operation,'ndvi');assert.equal(find('ndvi').request.params.red_dataset_id,null);
  assert.equal(find('document').request.start_page,1);assert.equal(find('text').request.action,'preview');
  assert.equal(find('plot').request.spec.collection,'records');assert.deepEqual(find('plot').request.spec.collection_path,[]);
  assert.equal(find('script').request.code,'');
 }
};
if(input.case==='__list__')console.log(JSON.stringify(Object.keys(cases)));
else{assert.ok(Object.hasOwn(cases,input.case),'Unknown harness case');await cases[input.case]();console.log(JSON.stringify({case:input.case,passed:true}));}
