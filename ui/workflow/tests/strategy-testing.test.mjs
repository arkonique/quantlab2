import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {BUILTINS,addEdge,clone,emptyGraph,createNode,compatible,setAtPath} from '../src/model.js';
import {buildLibrary,filterLibrary} from '../src/library.js';
import {inputPorts,outputPorts} from '../src/ports.js';
import {connectedInsertion,compatibleNodes,looseOrigin} from '../src/connections.js';
import {preferredOutput} from '../src/run-view.js';
import {STRATEGY_TESTING_PRESETS,STRATEGY_LOGIC_PRESETS,strategyChoices,strategyParamUpdate,strategyNote,resizeHypothesisFamily,parseStrategyParameter,loadStrategyTestOutput,strategyOutputKey} from '../src/strategy-testing.js';
import {components,all,text} from './strategy-ui-harness.mjs';

const presets=[...STRATEGY_TESTING_PRESETS,...STRATEGY_LOGIC_PRESETS],byOp=op=>clone(presets.find(item=>item.request.op===op)),root=fileURLToPath(new URL('../../../',import.meta.url));
const declarations=spawnSync('python',['-c','import json,sys;from quantlab.research_graphs import _outputs;print(json.dumps([_outputs(n) for n in json.load(sys.stdin)]))'],{cwd:root,input:JSON.stringify(presets.map(item=>({operation:item.operation,request:item.request}))),encoding:'utf8',timeout:20000});
assert.equal(declarations.status,0,declarations.stderr);const backend=JSON.parse(declarations.stdout);

test('strategy presets are additive, categorized and searchable without altering the original bootstrap',()=>{
 assert.equal(STRATEGY_TESTING_PRESETS.length,9);assert.equal(STRATEGY_LOGIC_PRESETS.length,1);
 assert.equal(new Set(presets.map(item=>item.id)).size,10);
 const library=buildLibrary([],[]);for(const item of STRATEGY_TESTING_PRESETS){const entry=library.find(row=>row.id===item.id);assert.deepEqual(entry.path,['Statistics & Econometrics','Strategy Testing & Robustness']);}
 assert.equal(filterLibrary(library,{category:'Stats',query:'permutation'}).length,3);
 assert.ok(BUILTINS.some(item=>item.operation==='stats'&&item.request.op==='bootstrap'));
 assert.equal(byOp('strategy_compare').request.params.periods_per_year,undefined);
 assert.equal(byOp('block_bootstrap').request.params.periods_per_year,252);
});

test('every new displayed output matches the live backend type declaration',()=>{
 presets.forEach((preset,index)=>{for(const port of outputPorts({operation:preset.operation,request:preset.request},{},true)){
  assert.ok(backend[index][port.port],preset.id+': '+port.port+' absent from backend');
  assert.equal(port.type,backend[index][port.port].type,preset.id+': '+port.port);
 }});
 const family=outputPorts(byOp('multiple_testing'),{});assert.ok(family.some(p=>p.port==='adjusted_p_values.1'&&p.type==='number'));assert.ok(family.some(p=>p.port==='rejected.0'&&p.type==='boolean'));
});

test('p-values create scalar comparisons and Boolean follow-up chains without scalar-to-Series coercion',()=>{
 const source=createNode(emptyGraph(),'stats',byOp('permutation_test').request,'Permutation'),origin=looseOrigin(source.graph,{nodeId:source.nodeId,handleId:'p_value',handleType:'source'},{});
 const legacy=BUILTINS.find(item=>item.id==='compare'),choices=compatibleNodes([...presets,legacy],source.graph,origin,{});
 assert.ok(choices.some(item=>item.id==='scalar_compare'));assert.deepEqual(choices.find(item=>item.id===legacy.id).connectionPorts.map(port=>port.port),['params.scalar']);
 const result=connectedInsertion(source.graph,byOp('scalar_compare'),origin,'a',{x:400,y:0},{});assert.equal(result.needsPath,false);assert.equal(result.graph.edges[0].from.port,'p_value');assert.equal(result.graph.nodes[1].request.params.scalar,.05);
 assert.equal(compatible('number','series'),false);assert.equal(compatible('boolean','boolean'),true);
 const boolean=outputPorts(result.graph.nodes[1],{});assert.deepEqual(boolean.map(p=>[p.port,p.type]),[['boolean','boolean']]);
 for(const target of [{operation:'logic',request:{op:'and'},port:'a'},{operation:'control',request:{op:'gate'},port:'condition'},{operation:'listener_action',request:{action:'notify'},port:'condition'}]){
  const created=createNode(result.graph,target.operation,target.request,'Follow up'),port=inputPorts(created.graph.nodes.at(-1),{}).find(port=>port.port===target.port);
  assert.equal(port.type,'boolean');assert.equal(addEdge(created.graph,{from:{node:result.nodeId,port:'boolean'},to:{node:created.nodeId,port:target.port}},{from:boolean[0],to:port}).edges.length,2);
 }
});

test('strategy parameter sockets survive nulling their literal values when wired',()=>{
 const node=byOp('monte_carlo_paths');for(const key of ['n_paths','block_length','horizon','initial_wealth','confidence'])node.request.params[key]=null;
 const ports=inputPorts(node,{});assert.equal(ports.find(p=>p.port==='params.n_paths').type,'integer');assert.equal(ports.find(p=>p.port==='params.initial_wealth').type,'number');
 const annual=byOp('block_bootstrap');assert.equal(inputPorts(annual,{}).find(p=>p.port==='params.periods_per_year').type,'number');
 const comparison=byOp('scalar_compare');comparison.request.params.scalar=null;assert.equal(inputPorts(comparison,{}).find(p=>p.port==='params.scalar').type,'number');
});

test('permutation designs switch only incompatible statistics and retain other parameters',()=>{
 const request=byOp('permutation_test').request,params=strategyParamUpdate(request,'design','circular');assert.equal(params.statistic,'correlation');assert.equal(params.seed,42);
 assert.deepEqual(strategyChoices({...request,params},'statistic'),['correlation','mean_product']);
 assert.equal(strategyParamUpdate({...request,params:{...params,statistic:'mean_product'}},'design','association').statistic,'mean_product');
 assert.equal(strategyParamUpdate({...request,params},'design','paired').statistic,'mean_difference');assert.equal(request.params.design,'paired');
 assert.match(strategyNote({...request,params:{design:'circular'}}),/already-lagged signal/);assert.match(strategyNote(byOp('strategy_compare').request),/approximate/);
 assert.match(strategyNote(byOp('monte_carlo_paths').request),/does not forecast prices/);
});

test('new numeric controls enforce native bounds without rounding, and annualization permits fractions',()=>{
 const request=byOp('monte_carlo_paths').request;
 for(const [key,raw]of [['n_paths',20001],['n_paths',1.5],['n_paths','9007199254740993'],['horizon',200001],['seed',-1],['confidence',1],['confidence',0],['drawdown_threshold',0],['drawdown_threshold',1.01],['ruin_threshold',1],['initial_wealth',0],['n_paths',''],['alpha',true]])assert.throws(()=>parseStrategyParameter(request,key,raw),key+' '+raw);
 for(const [key,raw,value]of [['n_paths','20000',20000],['seed','0',0],['drawdown_threshold',1,1],['ruin_threshold',0,0],['periods_per_year','365.25',365.25],['initial_wealth','1e15',1e15]])assert.equal(parseStrategyParameter(request,key,raw),value);
});

test('hypothesis families expose stable Float slots, protect overlap, and retain named correction outputs',()=>{
 const family=byOp('multiple_testing'),before=clone(family.request),grown=resizeHypothesisFamily(family.request,'add');assert.deepEqual(before.inputs.p_values,[null,null]);assert.deepEqual(grown.inputs.p_values,[null,null,null]);assert.equal(grown.params.hypothesis_ids[2],'hypothesis_3');
 assert.throws(()=>resizeHypothesisFamily({...family.request,...grown},'remove',0),/last hypothesis/);assert.deepEqual(resizeHypothesisFamily({...family.request,...grown},'remove',2).inputs.p_values,before.inputs.p_values);
 assert.deepEqual(inputPorts(family,{}).filter(p=>p.port.startsWith('inputs.')).map(p=>[p.port,p.type]),[['inputs.p_values','array'],['inputs.p_values.0','number'],['inputs.p_values.1','number']]);
 const source=createNode(emptyGraph(),'stats',byOp('permutation_test').request,'P-value'),created=createNode(source.graph,'stats',family.request,'Family');
 const wired=addEdge(created.graph,{from:{node:source.nodeId,port:'p_value'},to:{node:created.nodeId,port:'inputs.p_values.0'}},{from:{type:'number'},to:{type:'number'}});
 assert.equal(addEdge(wired,{from:{node:source.nodeId,port:'p_value'},to:{node:created.nodeId,port:'inputs.p_values.1'}},{from:{type:'number'},to:{type:'number'}}).edges.length,2);
 assert.throws(()=>addEdge(wired,{from:{node:source.nodeId,port:'result'},to:{node:created.nodeId,port:'inputs.p_values'}},{from:{type:'array'},to:{type:'array'}}),/already has a connection/);
 const whole=addEdge(created.graph,{from:{node:source.nodeId,port:'result'},to:{node:created.nodeId,port:'inputs.p_values'}},{from:{type:'array'},to:{type:'array'}});
 assert.throws(()=>addEdge(whole,{from:{node:source.nodeId,port:'p_value'},to:{node:created.nodeId,port:'inputs.p_values.1'}},{from:{type:'number'},to:{type:'number'}}),/already has a connection/);
 const many=byOp('multiple_testing');many.request.inputs.p_values=Array(40).fill(null);many.request.params.hypothesis_ids=Array.from({length:40},(_,i)=>'h'+i);assert.equal(outputPorts(many,{}).filter(p=>p.port.startsWith('adjusted_p_values.')).length,32);
});

test('actual parameter handlers reject invalid draws, honor connected controls and update compatible designs',()=>{
 const ui=components(),changes=[],request=byOp('permutation_test').request;try{
  let tree=ui.render(ui.Parameter,{request,name:'n_resamples',value:1999,onChange:(path,value)=>changes.push([path,value])});all(tree).find(p=>p.type==='input').props.onChange({target:{value:'2.5'}});tree=ui.render(ui.Parameter,{request,name:'n_resamples',value:1999,onChange:(path,value)=>changes.push([path,value])});assert.deepEqual(changes,[]);assert.match(text(tree),/exact whole number/);
  all(tree).find(p=>p.type==='input').props.onChange({target:{value:'299'}});assert.equal(changes.at(-1)[1].n_resamples,299);
  tree=ui.render(ui.Parameter,{request,name:'design',value:'paired',onChange:(path,value)=>changes.push([path,value])});all(tree).find(p=>p.type==='select').props.onChange({target:{value:'circular'}});assert.equal(changes.at(-1)[1].statistic,'correlation');
  tree=ui.render(ui.Parameter,{request,name:'n_resamples',value:null,onChange(){assert.fail('Connected control changed');},options:{connected:()=>true}});assert.match(text(tree),/Connected value/);assert.ok(!all(tree).some(p=>p.type==='input'));
 }finally{ui.cleanup();}
});

test('actual family controls preserve socket indices and disable deleting a wired slot',()=>{
 const ui=components(),request=byOp('multiple_testing').request,changes=[];try{
  let tree=ui.render(ui.HypothesisFamilyFields,{request,onChange:(path,value)=>changes.push([path,value]),options:{connected:port=>port==='inputs.p_values.1'}});assert.equal(all(tree).find(p=>p.type==='button'&&text(p)==='Remove last').props.disabled,true);
  all(tree).find(p=>p.type==='button'&&text(p)==='Add hypothesis').props.onClick();assert.deepEqual(changes.map(row=>row[0]),[['inputs'],['params']]);assert.equal(changes[0][1].p_values.length,3);assert.equal(changes[1][1].hypothesis_ids[2],'hypothesis_3');
  tree=ui.render(ui.HypothesisFamilyFields,{request,onChange(){},options:{connected:port=>port==='inputs.p_values'}});assert.match(text(tree),/connected array/);assert.ok(!all(tree).some(p=>p.type==='button'));
 }finally{ui.cleanup();}
});

test('retained result renderer treats a negative statistical finding as completed and never renders null as zero',()=>{
 const ui=components();try{
  const output={estimate:null,p_value:.71,ci_lower:null,ci_upper:null,reject_null:false,inference_available:true,summary_rows:{rows:[{observations:24,p_value:.71}]}};
  let tree=ui.render(ui.StrategyTestResult,{output,request:{op:'strategy_compare'}});assert.match(text(tree),/Null not rejected/);assert.match(text(tree),/Unavailable/);assert.ok(all(tree).some(p=>p.type==='table'));assert.ok(!/failed|failure/i.test(text(tree)));
  tree=ui.render(ui.StrategyTestResult,{output:{...output,inference_available:false,reject_null:null},request:{op:'strategy_compare'}});assert.match(text(tree),/Inference unavailable/);assert.ok(!text(tree).includes('Null not rejected'));
  tree=ui.render(ui.StrategyTestResult,{output:{estimate:1,ci_lower:.8,ci_upper:1.2,drawdown_probability:.1,ruin_probability:0},request:{op:'monte_carlo_paths'}});assert.match(text(tree),/Median terminal wealth/);assert.match(text(tree),/Scenario interval/);
 }finally{ui.cleanup();}
});

test('strategy result hydration validates exact step and operation before displaying evidence',async()=>{
 const workflowId='a'.repeat(32),stepId='test_1',payload={research_execution:{schema:'quantlab2.strategy-testing-execution.v1',operation:'permutation_test'},reject_null:false},response={step_id:stepId,operation:'stats',status:'completed',payload},calls=[];
 assert.equal(await loadStrategyTestOutput(async path=>{calls.push(path);return response;},{workflowId,stepId,operation:'permutation_test'}),payload);assert.deepEqual(calls,[`/api/workflows/${workflowId}/step-output/test_1`]);
 for(const changed of [{...response,step_id:'other'},{...response,status:'failed'},{...response,operation:'logic'},{...response,payload:{...payload,research_execution:{...payload.research_execution,operation:'block_bootstrap'}}}])await assert.rejects(()=>loadStrategyTestOutput(async()=>changed,{workflowId,stepId,operation:'permutation_test'}),/does not match/);
 assert.notEqual(strategyOutputKey(workflowId,stepId,'1'),strategyOutputKey(workflowId,stepId,'2'));
});

test('a completed terminal strategy test opens its retained Data result even when the null is not rejected',()=>{
 const graph={nodes:[{id:'test',operation:'stats',request:{op:'permutation_test'}}],edges:[]},receipt={graph_id:'a'.repeat(32),graph_revision:1,graph_receipt_hash:'b'.repeat(64),status:'completed'},run={receipt,graph:{graph,receipt:{graph_id:receipt.graph_id,revision:1,receipt_hash:receipt.graph_receipt_hash}},workflow:{status:'completed',steps:[{step_id:'test',status:'completed',output:{blob_hash:'c'.repeat(64),reject_null:false}}]}};
 assert.deepEqual(preferredOutput(run),{nodeId:'test',dock:'data'});run.workflow.status='failed';assert.equal(preferredOutput(run),null);
});
