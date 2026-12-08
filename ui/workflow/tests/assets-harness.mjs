import fs from 'node:fs';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {build} from './ui/workflow/node_modules/esbuild/lib/main.js';
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const source=`
import React from './ui/workflow/node_modules/react/index.js';
import {renderToStaticMarkup} from './ui/workflow/node_modules/react-dom/server.node.js';
import {resultPaths} from './ui/workflow/src/connection-dialog.jsx';
import {csvHeader,encodedFileOptions,FileImportDialog} from './ui/workflow/src/file-import.jsx';
export {csvHeader,encodedFileOptions,resultPaths};
export const markup=renderToStaticMarkup(<FileImportDialog file={{name:'own.csv',size:12000}} onCancel={()=>{}} onSubmit={()=>{}}/>);
`;
const result=await build({stdin:{contents:source,resolveDir:process.cwd(),loader:'jsx'},bundle:true,write:false,platform:'node',format:'cjs',logLevel:'silent'});
const target={exports:{}};
new Function('require','module','exports',result.outputFiles[0].text)(createRequire(import.meta.url),target,target.exports);
const {csvHeader,encodedFileOptions,resultPaths,markup}=target.exports;
if(input.case==='csv_header'){
 assert.deepEqual(csvHeader('\uFEFF"Ticker","Operating, cash","A""B"\r\n001,3,4'),['Ticker','Operating, cash','A"B']);
 assert.deepEqual(csvHeader('"Two\nlines",Value\n001,3'),['Two\nlines','Value']);
 assert.deepEqual(csvHeader(' identifier ,value'),[' identifier ','value']);
 for(const text of ['A,A\n','A,,B\n','"unterminated'])assert.throws(()=>csvHeader(text));
 assert.throws(()=>csvHeader('A,B',true));assert.throws(()=>csvHeader('x'.repeat(513)));
}
if(input.case==='file_options'){
 const value={name:'雪 / research',column_types:{ticker:'string',close:'number'},clock_columns:{event_time:'observed'},availability_policy:'unknown',simulated:false};
 const encoded=encodedFileOptions(value);assert.match(encoded,/^[A-Za-z0-9_-]+$/);assert.deepEqual(JSON.parse(Buffer.from(encoded,'base64url').toString('utf8')),value);
}
if(input.case==='result_paths'){const paths=resultPaths({covariance:[[1,0],[0,1]],nested:{value:2},'unsupported-key':3});assert.ok(paths.some(x=>JSON.stringify(x.path)==='["covariance"]'));assert.ok(paths.some(x=>JSON.stringify(x.path)==='["nested","value"]'));assert.ok(!paths.some(x=>x.path.includes('unsupported-key')));const large=Object.fromEntries(Array.from({length:100},(_,i)=>['f'+i,Object.fromEntries(Array.from({length:100},(_,j)=>['g'+j,j]))]));assert.ok(resultPaths(large).length<=240);}
if(input.case==='file_dialog'){
 assert.match(markup,/Import research file/);assert.match(markup,/<option value="unknown" selected="">/);assert.match(markup,/unverified/);assert.match(markup,/Import exact file/);assert.doesNotMatch(markup,/type="password"/);assert.doesNotMatch(markup,/textarea/);
}
console.log(JSON.stringify({case:input.case,passed:true}));
