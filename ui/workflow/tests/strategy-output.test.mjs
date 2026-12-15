import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {build} from '../node_modules/esbuild/lib/main.js';

const react=`const r=()=>globalThis.__strategyAppHooks;export const useState=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]=typeof initial==='function'?initial():initial;return[r().slots[i],next=>r().slots[i]=typeof next==='function'?next(r().slots[i]):next];};export const useRef=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]={current:initial};return r().slots[i];};export const useEffect=(fn,deps)=>{const i=r().cursor++,old=r().slots[i];if(!old||!deps||deps.some((x,i)=>!Object.is(x,old.deps[i]))){const state={deps};r().slots[i]=state;r().effects.push(()=>{old?.cleanup?.();state.cleanup=fn();});}};export const useLayoutEffect=()=>{};export const useMemo=fn=>fn();export const useCallback=fn=>fn;const React={createElement:(type,props,...children)=>({type,props:{...props,children}}),Fragment:'fragment'};export default React;`;
const source=readFileSync(new URL('../src/index.jsx',import.meta.url),'utf8')+'\nexport {App,retained};';
const output=await build({stdin:{contents:source,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'jsx'},bundle:true,write:false,format:'cjs',platform:'node',loader:{'.css':'empty'},logLevel:'silent',plugins:[{name:'hooks',setup(builder){builder.onResolve({filter:/^(react|react-dom\/client|@xyflow\/react)$/},args=>({path:args.path,namespace:'strategy-output-test'}));builder.onLoad({filter:/.*/,namespace:'strategy-output-test'},args=>({contents:args.path==='react'?react:args.path==='react-dom/client'?'export const createRoot=()=>({render(){},unmount(){}});':'export const ReactFlow="flow",ReactFlowProvider="provider",Background="background",Controls="controls",ControlButton="control",MiniMap="minimap",Handle="handle",Position={Left:"left",Right:"right"};',loader:'js'}));}}]});
const all=element=>!element||typeof element!=='object'?[]:[element,...[element.props?.children].flat(Infinity).flatMap(all)],settle=()=>new Promise(resolve=>setImmediate(resolve));

test('actual App hydrates new test results from the exact workflow and rejects a late older result',async()=>{
 const oldWindow=globalThis.window,oldFetch=globalThis.fetch;globalThis.window={addEventListener(){},removeEventListener(){}};globalThis.__strategyAppHooks={cursor:0,slots:[],effects:[]};
 try{
  const module={exports:{}};new Function('module','exports',output.outputFiles[0].text)(module,module.exports);const {App,retained}=module.exports;
  const graph={schema:'quantlab2.research-graph.v1',name:'Permutation',hypothesis:'',project_id:null,nodes:[{id:'test',operation:'stats',request:{op:'permutation_test',params:{design:'paired',statistic:'mean_difference',mode:'monte_carlo',alternative:'greater',n_resamples:99,seed:42,alpha:.05}}}],edges:[],layout:{nodes:{test:{x:0,y:0}},viewport:{x:0,y:0,zoom:1}}};
  const saved={graph,receipt:{graph_id:'d'.repeat(32),revision:1,receipt_hash:'e'.repeat(64)},current_revision:1,history:[{revision:1}]};
  function run(id){return{receipt:{id:id.repeat(32),graph_id:saved.receipt.graph_id,graph_revision:1,graph_receipt_hash:saved.receipt.receipt_hash,workflow_id:id.repeat(32),status:'completed'},graph:structuredClone(saved),workflow:{id:id.repeat(32),status:'completed',steps:[{step_id:'test',operation:'stats',status:'completed',output:{blob_hash:id.repeat(64)}}]}};}
  retained.draft=graph;retained.saved=saved;retained.selected='test';retained.run=run('1');const deferred={},calls=[];
  globalThis.fetch=async(path,options)=>{calls.push(path);if(/^\/api\/workflows\/[^/]+\/step-output\/test$/.test(path))return{ok:true,json:()=>new Promise(resolve=>deferred[path.split('/')[3][0]]=resolve)};
   const value=path.endsWith('/capabilities')?{operations:{}}:path==='/api/research/custom-nodes'?{nodes:[],errors:[],directory:''}:path==='/api/connections'?{connections:[]}:[];return{ok:true,json:async()=>value};};
  function render(){globalThis.__strategyAppHooks.cursor=0;return App({options:{}});}function effects(){for(const effect of globalThis.__strategyAppHooks.effects.splice(0))effect();}
  let tree=render();effects();await settle();tree=render();effects();assert.ok(deferred['1']);
  const index=globalThis.__strategyAppHooks.slots.findIndex(value=>value?.receipt?.id==='1'.repeat(32));assert.ok(index>=0);globalThis.__strategyAppHooks.slots[index]=run('2');tree=render();effects();await settle();
  function response(value){return{step_id:'test',operation:'stats',status:'completed',payload:{estimate:value,p_value:.7,reject_null:false,inference_available:true,research_execution:{schema:'quantlab2.strategy-testing-execution.v1',operation:'permutation_test'}}};}
  deferred['2'](response(42));await settle();tree=render();effects();let result=all(tree).find(row=>typeof row.type==='function'&&row.type.name==='StrategyTestResult');assert.ok(result);assert.equal(result.props.output.estimate,42);assert.equal(result.props.output.reject_null,false);
  deferred['1'](response(-1));await settle();tree=render();result=all(tree).find(row=>typeof row.type==='function'&&row.type.name==='StrategyTestResult');assert.equal(result.props.output.estimate,42);
  globalThis.__strategyAppHooks.slots[index]=run('3');tree=render();effects();result=all(tree).find(row=>typeof row.type==='function'&&row.type.name==='StrategyTestResult');assert.equal(result.props.output,null,'Do not show old results while loading another exact workflow');
  assert.deepEqual(calls.filter(path=>path.includes('/step-output/')),['1','2','3'].map(id=>`/api/workflows/${id.repeat(32)}/step-output/test`));
 }finally{for(const slot of globalThis.__strategyAppHooks.slots)if(typeof slot?.cleanup==='function')slot.cleanup();globalThis.window=oldWindow;globalThis.fetch=oldFetch;delete globalThis.__strategyAppHooks;}
});
