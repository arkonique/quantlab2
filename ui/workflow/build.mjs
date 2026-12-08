import {build} from 'esbuild';
import {readFile, writeFile, mkdir, readdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const base=path.dirname(fileURLToPath(import.meta.url));
const web=path.resolve(base,'../../web');
await build({entryPoints:[path.join(base,'src/index.jsx')],outfile:path.join(web,'workflow.js'),bundle:true,minify:true,
  format:'iife',platform:'browser',target:['chrome120'],legalComments:'external',
  define:{'process.env.NODE_ENV':'"production"'},logLevel:'info'});

const lock=JSON.parse(await readFile(path.join(base,'package-lock.json'),'utf8'));
const notices=[];
const packages=[];
for(const [relative,entry] of Object.entries(lock.packages)){
  if(!relative||entry.dev)continue;
  const folder=path.join(base,relative);
  const meta=JSON.parse(await readFile(path.join(folder,'package.json'),'utf8'));
  const files=await readdir(folder);
  const licenses=files.filter(name=>/^(?:license|copying)(?:\.|$)/i.test(name)).sort();
  let text,noticeSource;
  if(!licenses.length&&meta.name==='react-compiler-runtime'&&meta.version==='1.0.0'&&meta.license==='MIT'){
    // Its source header refers to the React repository root license, omitted from the tarball.
    const license=await readFile(path.join(base,'node_modules/react/LICENSE'),'utf8');
    if(createHash('sha256').update(license).digest('hex')!=='da6d3703ed11cbe42bd212c725957c98da23cbff1998c05fa4b3d976d1a58e93')throw Error('React root license changed; review before repinning');
    text=[license];noticeSource='https://github.com/facebook/react/blob/v19.3.1/LICENSE';
  }else{
    if(!licenses.length)throw Error('Review missing license text: '+meta.name);
    text=await Promise.all(licenses.map(name=>readFile(path.join(folder,name),'utf8')));
    noticeSource=licenses.map(name=>relative+'/'+name).join(', ');
  }
  notices.push(meta.name+' '+meta.version+'\n'+text.join('\n'));
  packages.push({name:meta.name,version:meta.version,license:meta.license,integrity:entry.integrity,
    source:entry.resolved,notice_source:noticeSource,notice_sha256:createHash('sha256').update(text.join('\n')).digest('hex')});
}
const folder=path.join(web,'vendor/workflow');
await mkdir(folder,{recursive:true});
await writeFile(path.join(folder,'LICENSES.txt'),notices.join('\n\n'+'='.repeat(72)+'\n\n')+'\n');
const assets=[];
for(const name of ['workflow.js','workflow.css','workflow.js.LEGAL.txt']){
  const bytes=await readFile(path.join(web,name));
  assets.push({path:name,bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
}
await writeFile(path.join(folder,'manifest.json'),JSON.stringify({schema:'quantlab2.workflow-ui-assets.v1',packages,assets},null,2)+'\n');
