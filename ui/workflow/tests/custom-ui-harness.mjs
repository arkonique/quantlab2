import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {build} from '../node_modules/esbuild/lib/main.js';

// Run actual component handlers with transient hooks; user source remains inert data.
const react=`const r=()=>globalThis.__customHooks;
export const useState=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]=typeof initial==='function'?initial():initial;return[r().slots[i],next=>r().slots[i]=typeof next==='function'?next(r().slots[i]):next];};
export const useRef=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]={current:initial};return r().slots[i];};
export const useEffect=(fn,deps)=>{const i=r().cursor++;if(!(i in r().slots)){r().slots[i]={deps};r().effects.push(fn);}};
const React={createElement:(type,props,...children)=>{if(props?.ref&&typeof props.ref==='object'&&!props.ref.current)props.ref.current={open:false,value:'',showModal(){this.open=true;},close(){this.open=false;},click(){},focus(){}};return{type,props:{...props,children}};},Fragment:'fragment'};export default React;`;
const output=await build({stdin:{contents:readFileSync(new URL('../src/custom-nodes.jsx',import.meta.url),'utf8')+'\nexport {CustomValue};',resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'jsx'},bundle:true,write:false,format:'cjs',platform:'node',loader:{'.css':'empty'},logLevel:'silent',plugins:[{name:'transient-hooks',setup(builder){builder.onResolve({filter:/^react$/},()=>({path:'react',namespace:'custom-test'}));builder.onLoad({filter:/.*/,namespace:'custom-test'},()=>({contents:react,loader:'js'}));}}]});
export const all=element=>!element||typeof element!=='object'?[]:[element,...[element.props?.children].flat(Infinity).flatMap(all)];
export const text=element=>element==null?'':typeof element==='object'?[element.props?.children].flat(Infinity).map(text).join(''):String(element);
export const settle=()=>new Promise(resolve=>setImmediate(resolve));
export function components(){
 globalThis.__customHooks={cursor:0,slots:[],effects:[],cleanups:[]};
 const module={exports:{}};new Function('module','exports',output.outputFiles[0].text)(module,module.exports);
 return {...module.exports,render(fn,props){globalThis.__customHooks.cursor=0;return fn(props);},effects(){for(const effect of globalThis.__customHooks.effects.splice(0)){const cleanup=effect();if(typeof cleanup==='function')globalThis.__customHooks.cleanups.push(cleanup);}},cleanup(){for(const cleanup of globalThis.__customHooks.cleanups.splice(0))cleanup();delete globalThis.__customHooks;}};
}
