import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {build} from '../node_modules/esbuild/lib/main.js';

// Execute the production App handlers with in-memory hooks, without a browser or provider.
const react=`const r=()=>globalThis.__studyHooks;export const useState=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]=typeof initial==='function'?initial():initial;return[r().slots[i],next=>r().slots[i]=typeof next==='function'?next(r().slots[i]):next];};export const useRef=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]={current:initial};return r().slots[i];};export const useEffect=()=>{};export const useLayoutEffect=()=>{};export const useMemo=fn=>fn();export const useCallback=fn=>fn;const React={createElement:(type,props,...children)=>({type,props:{...props,children}}),Fragment:'fragment'};export default React;`;
const component=readFileSync(new URL('../src/index.jsx',import.meta.url),'utf8')+'\nexport {App,retained};';
const output=await build({stdin:{contents:component,resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'jsx'},bundle:true,write:false,format:'cjs',platform:'node',loader:{'.css':'empty'},logLevel:'silent',plugins:[{name:'in-memory-ui',setup(build){
 build.onResolve({filter:/^(react|react-dom\/client|@xyflow\/react)$/},args=>({path:args.path,namespace:'test-ui'}));
 build.onLoad({filter:/.*/,namespace:'test-ui'},args=>({contents:args.path==='react'?react:args.path==='react-dom/client'?'export const createRoot=()=>({render(){},unmount(){}});':'export const ReactFlow="flow",ReactFlowProvider="provider",Background="background",Controls="controls",ControlButton="control",MiniMap="minimap",Handle="handle",Position={Left:"left",Right:"right"};',loader:'js'}));
}}]});
const graph=(name,id='d'.repeat(32))=>({schema:'quantlab2.research-graph.v1',name,hypothesis:'Unsaved research question',project_id:null,nodes:[{id:'data',operation:'dataset',request:{dataset_id:id}}],edges:[],layout:{nodes:{data:{x:123,y:456}},viewport:{x:18,y:27,zoom:.7}}});
const saved=value=>({graph:structuredClone(value),receipt:{graph_id:'a'.repeat(32),revision:1,receipt_hash:'b'.repeat(64)},current_revision:1,history:[{revision:1}],validation:{ready:true,issues:[]}});
function all(element){if(!element||typeof element!=='object')return [];return[element,...[element.props?.children].flat(Infinity).flatMap(all)];}
const text=element=>element==null?'':typeof element==='object'?[element.props?.children].flat(Infinity).map(text).join(''):String(element);

test('actual study install and Restore previous draft preserve unsaved new and existing saved canvases',async()=>{
 const priorWindow=globalThis.window,priorFetch=globalThis.fetch,priorFrame=globalThis.requestAnimationFrame;
 try{
  for(const withSaved of [false,true]){
   globalThis.window={};globalThis.__studyHooks={cursor:0,slots:[]};globalThis.requestAnimationFrame=fn=>fn();
   const target={exports:{}};new Function('module','exports',output.outputFiles[0].text)(target,target.exports);
   const {App,retained}=target.exports,original=graph('My unfinished graph'),originalSaved=withSaved?saved(graph('Earlier saved name')):null;
   retained.draft=structuredClone(original);retained.saved=structuredClone(originalSaved);retained.selected='data';
   const primary=saved(graph('Installed study','e'.repeat(32)));primary.receipt.graph_id='f'.repeat(32);
   const installation={example_id:'chosen_study',graph:primary,graphs:[primary],project:{project_id:'c'.repeat(32)},datasets:[{id:'e'.repeat(32)}]},requests=[];
   globalThis.fetch=async(path,options)=>{
    requests.push({path,method:options.method,body:options.body&&JSON.parse(options.body)});
    const value=path.endsWith('/install')?installation:path==='/api/datasets'?[{id:'d'.repeat(32),name:'My source',count:1},{id:'e'.repeat(32),name:'Study source',count:1}]:path==='/api/connections'?{connections:[]}:path==='/api/projects'?[installation.project]:path==='/api/research/graphs'?[{graph_id:primary.receipt.graph_id,name:primary.graph.name}]:path.endsWith('/runs')?[]:path==='/api/research/graphs/'+primary.receipt.graph_id?primary:null;
    assert.notEqual(value,null,'Unexpected API request '+path);return{ok:true,json:async()=>value};
   };
   const render=()=>{globalThis.__studyHooks.cursor=0;return App({options:{datasets:[{id:'d'.repeat(32),name:'My source',count:1}]}});};
   let tree=render();const launch=all(tree).find(element=>element.type==='button'&&text(element)==='Bundled studies');assert.ok(launch);launch.props.onClick();
   tree=render();const modal=all(tree).find(element=>typeof element.props?.onInstall==='function');assert.ok(modal);await modal.props.onInstall({id:'chosen_study'});
   tree=render();assert.equal(all(tree).find(element=>element.props?.['aria-label']==='Graph name').props.value,'Installed study');
   assert.deepEqual(retained.studyReturn.graph,original);assert.deepEqual(retained.studyReturn.saved,originalSaved);
   if(withSaved)assert.deepEqual(retained.drafts.get(originalSaved.receipt.graph_id).graph,original);
   const restore=all(tree).find(element=>element.type==='button'&&text(element)==='Restore previous draft');assert.ok(restore);restore.props.onClick();
   tree=render();assert.equal(all(tree).find(element=>element.props?.['aria-label']==='Graph name').props.value,original.name);
   assert.deepEqual(retained.draft,original);assert.equal(retained.studyReturn,null);
   assert.deepEqual(retained.drafts.get(primary.receipt.graph_id).graph,primary.graph);
   assert.deepEqual(requests.filter(request=>request.method==='POST').map(request=>[request.path,request.body]),[['/api/research/examples/chosen_study/install',{}]]);
   assert.ok(requests.every(request=>!request.path.includes('/jobs')&&!request.path.includes('/run')||request.path.endsWith('/runs')));
  }
 }finally{globalThis.window=priorWindow;globalThis.fetch=priorFetch;globalThis.requestAnimationFrame=priorFrame;delete globalThis.__studyHooks;}
});
