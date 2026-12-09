import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {build} from '../node_modules/esbuild/lib/main.js';

const react=`const r=()=>globalThis.__customOutputHooks;export const useState=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]=typeof initial==='function'?initial():initial;return[r().slots[i],next=>r().slots[i]=typeof next==='function'?next(r().slots[i]):next];};export const useRef=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]={current:initial};return r().slots[i];};export const useEffect=(fn,deps)=>{const i=r().cursor++,old=r().slots[i];if(!old||!deps||deps.some((x,i)=>!Object.is(x,old.deps[i]))){r().slots[i]={deps};r().effects.push(fn);}};export const useLayoutEffect=()=>{};export const useMemo=fn=>fn();export const useCallback=fn=>fn;const React={createElement:(type,props,...children)=>({type,props:{...props,children}}),Fragment:'fragment'};export default React;`;
const source=readFileSync(new URL('../src/index.jsx',import.meta.url),'utf8')+'\nexport {App,retained};';
const output=await build({stdin:{contents:source,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'jsx'},bundle:true,write:false,format:'cjs',platform:'node',loader:{'.css':'empty'},logLevel:'silent',plugins:[{name:'hooks',setup(builder){builder.onResolve({filter:/^(react|react-dom\/client|@xyflow\/react)$/},args=>({path:args.path,namespace:'output-test'}));builder.onLoad({filter:/.*/,namespace:'output-test'},args=>({contents:args.path==='react'?react:args.path==='react-dom/client'?'export const createRoot=()=>({render(){},unmount(){}});':'export const ReactFlow="flow",ReactFlowProvider="provider",Background="background",Controls="controls",ControlButton="control",MiniMap="minimap",Handle="handle",Position={Left:"left",Right:"right"};',loader:'js'}));}}]});
const all=element=>!element||typeof element!=='object'?[]:[element,...[element.props?.children].flat(Infinity).flatMap(all)];
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const identity=id=>({kind:'custom_node',script_id:id.repeat(32),definition_sha256:'a'.repeat(64),source_sha256:'b'.repeat(64),signature_sha256:'c'.repeat(64),outputs_hash:id.repeat(64),status:'succeeded'});

test('actual App hydrates workflow identity-only custom output; a late older run cannot overwrite the new result',async()=>{
 const oldWindow=globalThis.window,oldFetch=globalThis.fetch;globalThis.window={addEventListener(){},removeEventListener(){}};globalThis.__customOutputHooks={cursor:0,slots:[],effects:[]};
 try{
  const module={exports:{}};new Function('module','exports',output.outputFiles[0].text)(module,module.exports);const {App,retained}=module.exports;
  const graph={schema:'quantlab2.research-graph.v1',name:'Custom output',hypothesis:'',project_id:null,nodes:[{id:'custom',operation:'custom_node',request:{definition:{name:'Measure',parameters:[],outputs:[{name:'result',type:'number',schema:{type:'number'}}]},inputs:{}}}],edges:[],layout:{nodes:{custom:{x:0,y:0}},viewport:{x:0,y:0,zoom:1}}};
  const saved={graph,receipt:{graph_id:'d'.repeat(32),revision:1,receipt_hash:'e'.repeat(64)},current_revision:1,history:[{revision:1}]};
  function run(id){return{receipt:{id:id.repeat(32),graph_id:saved.receipt.graph_id,graph_revision:1,graph_receipt_hash:saved.receipt.receipt_hash,workflow_id:'f'.repeat(32),status:'completed'},graph:structuredClone(saved),workflow:{status:'completed',steps:[{step_id:'custom',status:'completed',output:identity(id)}]}};}
  retained.draft=graph;retained.saved=saved;retained.selected='custom';retained.run=run('1');const deferred={},calls=[];
  globalThis.fetch=async(path,options)=>{calls.push(path);if(path.startsWith('/api/research/custom-node-runs/'))return{ok:true,json:()=>new Promise(resolve=>deferred[path.at(-1)]=resolve)};
   const value=path.endsWith('/capabilities')?{operations:{}}:path==='/api/research/custom-nodes'?{nodes:[],errors:[],directory:''}:path==='/api/connections'?{connections:[]}:[];return{ok:true,json:async()=>value};};
  function render(){globalThis.__customOutputHooks.cursor=0;return App({options:{}});}function effects(){for(const effect of globalThis.__customOutputHooks.effects.splice(0))effect();}
  let tree=render();effects();await settle();tree=render();effects();assert.ok(deferred['1']);assert.equal(all(tree).filter(row=>typeof row.type==='function'&&row.type.name==='CustomResult').length,0);
  const index=globalThis.__customOutputHooks.slots.findIndex(value=>value?.receipt?.id==='1'.repeat(32));assert.ok(index>=0);globalThis.__customOutputHooks.slots[index]=run('2');tree=render();effects();await settle();
  const second={...identity('2'),outputs:{result:42}};deferred['2'](second);await settle();tree=render();effects();let result=all(tree).find(row=>typeof row.type==='function'&&row.type.name==='CustomResult');assert.ok(result);assert.equal(result.props.output.script_id,'2'.repeat(32));assert.equal(result.props.output.outputs.result,42);
  deferred['1']({...identity('1'),outputs:{result:-1}});await settle();tree=render();result=all(tree).find(row=>typeof row.type==='function'&&row.type.name==='CustomResult');assert.equal(result.props.output.script_id,'2'.repeat(32));assert.equal(result.props.output.outputs.result,42);
  assert.deepEqual(calls.filter(path=>path.startsWith('/api/research/custom-node-runs/')),['/api/research/custom-node-runs/'+'1'.repeat(32),'/api/research/custom-node-runs/'+'2'.repeat(32)]);
 }finally{globalThis.window=oldWindow;globalThis.fetch=oldFetch;delete globalThis.__customOutputHooks;}
});
