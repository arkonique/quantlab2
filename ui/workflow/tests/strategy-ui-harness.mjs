import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {build} from '../node_modules/esbuild/lib/main.js';

const react=`const r=()=>globalThis.__strategyHooks;export const useState=initial=>{const i=r().cursor++;if(!(i in r().slots))r().slots[i]=typeof initial==='function'?initial():initial;return[r().slots[i],next=>r().slots[i]=typeof next==='function'?next(r().slots[i]):next];};const React={createElement:(type,props,...children)=>({type,props:{...props,children}}),Fragment:'fragment'};export default React;`;
const output=await build({stdin:{contents:readFileSync(new URL('../src/strategy-testing.jsx',import.meta.url),'utf8')+'\nexport {Parameter};',resolveDir:fileURLToPath(new URL('../src',import.meta.url)),loader:'jsx'},bundle:true,write:false,format:'cjs',platform:'node',logLevel:'silent',plugins:[{name:'strategy-hooks',setup(builder){builder.onResolve({filter:/^react$/},()=>({path:'react',namespace:'strategy-test'}));builder.onLoad({filter:/.*/,namespace:'strategy-test'},()=>({contents:react,loader:'js'}));}}]});
export const all=element=>!element||typeof element!=='object'?[]:[element,...[element.props?.children].flat(Infinity).flatMap(all)];
export const text=element=>element==null?'':typeof element==='object'?[element.props?.children].flat(Infinity).map(text).join(''):String(element);
export function components(){globalThis.__strategyHooks={cursor:0,slots:[]};const module={exports:{}};new Function('module','exports',output.outputFiles[0].text)(module,module.exports);return{...module.exports,render(fn,props){globalThis.__strategyHooks.cursor=0;return fn(props);},cleanup(){delete globalThis.__strategyHooks;}};}
