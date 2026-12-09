import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {buildLibrary,filterLibrary,libraryTree} from '../src/library.js';
import {customInventory,readCustomSource,customTimeout,customLibraryNodes,pendingCustomFavorites,customScalar,loadCustomOutput,unsafeDeclaredInteger,CUSTOM_SOURCE_LIMIT} from '../src/custom-nodes.js';
import {inputPorts,outputPorts} from '../src/ports.js';
import {createNode,emptyGraph,clone,addEdge} from '../src/model.js';
import {looseOrigin,compatibleNodes,connectedInsertion} from '../src/connections.js';
import {components,all,text,settle} from './custom-ui-harness.mjs';

const code=`# quantlab-node: {"function":"features","name":"Feature measures","category":"News measures","output_names":["score","rows"]}
raise RuntimeError("Discovery must never execute this file")
def features(data: Dataset, threshold: float = 0.0, enabled: bool = False, title: str = "", weights: list[float] = [], settings: dict[str, int] = {}, pair: tuple[int, str] = (2,"x")) -> tuple[float,list[dict[str,JSON]]]:
    return threshold, data['records']
`;
const root=fileURLToPath(new URL('../../../',import.meta.url));
const parsed=spawnSync('python',['-c','import json,sys;from quantlab.custom_nodes import discover,_entry;p=json.load(sys.stdin);n,e=discover(p["filename"],p["code"]);print(json.dumps({"nodes":[_entry(x) for x in n],"errors":e,"directory":"custom-nodes"}))'],{cwd:root,input:JSON.stringify({filename:'Feature measures.py',code}),encoding:'utf8',timeout:20000});
assert.equal(parsed.status,0,parsed.stderr);const inventory=customInventory(JSON.parse(parsed.stdout));assert.deepEqual(inventory.errors,[]);const descriptor=inventory.nodes[0],item=customLibraryNodes(inventory.nodes)[0];
const file=(name,source)=>{const bytes=new TextEncoder().encode(source);return{name,size:bytes.length,arrayBuffer:async()=>bytes.buffer};};

test('actual discovered descriptor becomes a categorized, searchable pinned node without executing source',()=>{
 const library=buildLibrary([],[],false,inventory.nodes),custom=library.find(row=>row.id===item.id);
 assert.equal(custom.operation,'custom_node');assert.deepEqual(custom.path,['Custom nodes','News measures']);
 assert.equal(custom.request.definition.code,code);assert.equal(custom.request.inputs.threshold,0);assert.equal(custom.request.inputs.enabled,false);assert.equal(custom.request.inputs.title,'');
 assert.equal(filterLibrary(library,{query:'python feature measures.py',category:'Custom'}).length,1);
 assert.equal(libraryTree([custom])[0].label,'Custom nodes');custom.request.inputs.weights.push(5);assert.deepEqual(descriptor.template.inputs.weights,[]);
});

test('custom source reader preserves UTF-8, CRLF and BOM, with exact byte bounds and invalid-file rejection',async()=>{
 const source='\ufeff# café\r\ndef value():\r\n    return 0\r\n';assert.deepEqual(await readCustomSource(file('Value.cpp',source)),{filename:'Value.cpp',code:source});
 const exact='x'.repeat(CUSTOM_SOURCE_LIMIT);assert.equal((await readCustomSource(file('exact.py',exact))).code.length,CUSTOM_SOURCE_LIMIT);
 for(const invalid of [file('../bad.py','x'),file('bad.js','x'),file('empty.py',''),file('large.py',exact+'x'),{name:'bad.py',size:1,arrayBuffer:async()=>new Uint8Array([255]).buffer},{name:'changed.py',size:2,arrayBuffer:async()=>new Uint8Array([97]).buffer}])await assert.rejects(()=>readCustomSource(invalid));
});

test('custom typed sockets match the actual descriptor and survive folder disappearance',()=>{
 const node={id:'user_function',operation:'custom_node',request:clone(item.request)};
 assert.deepEqual(inputPorts(node,{}).map(port=>[port.port,port.type]),descriptor.inputs.map(port=>[port.port,port.type]));
 assert.deepEqual(outputPorts(node,{}).filter(port=>port.port.startsWith('outputs.')).map(port=>[port.port,port.type]),descriptor.outputs.map(port=>[port.port,port.type]));
 assert.ok(outputPorts(node,{}).some(port=>port.port==='script_id'));assert.ok(outputPorts(node,{}).some(port=>port.port==='artifact_id'));
 assert.ok(outputPorts(node,{},true).some(port=>port.port==='artifact_id'&&port.type==='artifact_id'));
 assert.equal(node.request.definition.source_sha256,descriptor.source_sha256);assert.equal(inputPorts(node,{operations:{}})[0].type,'dataset_id');
});

test('one Data wire selects an annotated Dataset input; literal defaults remain unchanged',()=>{
 const caps={operations:{dataset:{outputs:{dataset:{type:'dataset',path:[]}}}}},source=createNode(emptyGraph(),'dataset',{dataset_id:'a'.repeat(32)},'Data'),origin=looseOrigin(source.graph,{nodeId:source.nodeId,handleId:'dataset',handleType:'source'},caps,false);
 const choices=compatibleNodes([item],source.graph,origin,caps);assert.deepEqual(choices[0].connectionPorts.map(port=>port.port),['inputs.data']);
 const inserted=connectedInsertion(source.graph,item,origin,'inputs.data',{x:400,y:0},caps);assert.equal(inserted.needsPath,false);assert.equal(inserted.graph.edges[0].to.port,'inputs.data');
 assert.deepEqual(inserted.graph.nodes[1].request.dataset_ids,[]);assert.equal(inserted.graph.nodes[1].request.inputs.threshold,0);assert.equal(inserted.graph.nodes[1].request.inputs.enabled,false);
});

test('named JSON outputs connect whole values directly; all-output paths are explicit and bounded',()=>{
 const made=createNode(emptyGraph(),item.operation,item.request,item.name),source=made.graph.nodes[0],start=looseOrigin(made.graph,{nodeId:source.id,handleId:'outputs.score',handleType:'source'},{});
 const inserted=connectedInsertion(made.graph,item,start,'inputs.threshold',{x:400,y:0},{});assert.equal(inserted.needsPath,false);assert.equal(inserted.graph.edges.length,1);
 assert.equal(inserted.graph.nodes[1].request.inputs.threshold,null);
 const origin=looseOrigin(made.graph,{nodeId:source.id,handleId:'result',handleType:'source'},{},true);
 const awaiting=connectedInsertion(made.graph,item,origin,'inputs.threshold',{x:400,y:0},{},true);assert.equal(awaiting.needsPath,true);assert.equal(awaiting.graph.edges.length,0);
 const connected=connectedInsertion(made.graph,item,origin,'inputs.threshold',{x:400,y:0},{},true,['score']);assert.deepEqual(connected.graph.edges[0].from.path,['score']);
 assert.throws(()=>addEdge(connected.graph,{from:{node:source.id,port:'result',path:['__proto__']},to:{node:connected.nodeId,port:'inputs.title'}}),/Invalid result/);
});

test('each named output artifact can connect to publication while the first-artifact alias remains compatible',()=>{
 const source=createNode(emptyGraph(),item.operation,item.request,item.name),ports=outputPorts(source.graph.nodes[0],{});
 assert.deepEqual(ports.filter(port=>port.port.startsWith('artifacts.')).map(port=>[port.port,port.type,port.label]),[['artifacts.score','artifact_id','score artifact'],['artifacts.rows','artifact_id','rows artifact']]);
 assert.ok(ports.some(port=>port.port==='artifact_id'&&port.type==='artifact_id'));
 const start=looseOrigin(source.graph,{nodeId:source.nodeId,handleId:'artifacts.rows',handleType:'source'},{}),publish={id:'publish',name:'Publish output',operation:'publish',request:{script_id:null,artifact_id:null}};
 const choices=compatibleNodes([publish],source.graph,start,{});assert.deepEqual(choices[0].connectionPorts.map(port=>port.port),['artifact_id']);
 const inserted=connectedInsertion(source.graph,publish,start,'artifact_id',{x:400,y:0},{});assert.equal(inserted.needsPath,false);assert.deepEqual(inserted.graph.edges[0].from,{node:source.nodeId,port:'artifacts.rows'});
 assert.equal(inserted.graph.nodes[1].request.script_id,null);
});

test('precision checks follow declared integer collections and leave numeric or untyped JSON doubles alone',()=>{
 const rounded=Number('9007199254740993');assert.equal(unsafeDeclaredInteger(rounded,{type:'integer'}),true);assert.equal(unsafeDeclaredInteger(Number.MAX_SAFE_INTEGER,{type:'integer'}),false);
 assert.equal(unsafeDeclaredInteger(null,{type:'integer',nullable:true}),false);
 assert.equal(unsafeDeclaredInteger([1,rounded],{type:'array',items:{type:'integer'}}),true);
 assert.equal(unsafeDeclaredInteger({a:1,b:[rounded]},{type:'object',values:{type:'array',items:{type:'integer'}}}),true);
 assert.equal(unsafeDeclaredInteger([1,rounded],{type:'array',prefixItems:[{type:'number'},{type:'integer'}]}),true);
 assert.equal(unsafeDeclaredInteger([rounded,1],{type:'array',prefixItems:[{type:'number'},{type:'integer'}]}),false);
 for(const schema of [{type:'number'},{type:'json'},{type:'array',items:{type:'number'}},{type:'object',values:{type:'json'}}])assert.equal(unsafeDeclaredInteger(schema.type==='array'?[rounded]:schema.type==='object'?{value:rounded}:rounded,schema),false);
});

test('typed primitive controls preserve zero/false and emit finite values to exact input paths',()=>{
 const ui=components(),changes=[];try{
  let tree=ui.render(ui.CustomValue,{schema:{type:'number'},value:0,label:'threshold',datasets:[],onChange:value=>changes.push(value)});
  let control=all(tree).find(row=>row.type==='input');assert.equal(control.props.value,0);assert.equal(control.props.type,'number');control.props.onChange({target:{value:'2.5'}});assert.deepEqual(changes,[2.5]);
  tree=ui.render(ui.CustomValue,{schema:{type:'boolean'},value:false,label:'enabled',datasets:[],onChange:value=>changes.push(value)});control=all(tree).find(row=>row.type==='select');assert.equal(control.props.value,'false');control.props.onChange({target:{value:'true'}});assert.equal(changes.at(-1),true);
 }finally{ui.cleanup();}
});

test('tuple and dictionary forms use declared element types and retain complete structured values',()=>{
 const ui=components();try{
  let changed;const tuple=ui.render(ui.CustomValue,{schema:{type:'array',prefixItems:[{type:'integer'},{type:'string'}]},value:[2,'x'],label:'pair',datasets:[],onChange:value=>changed=value});
  const fields=all(tuple).filter(row=>row.type===ui.CustomValue);assert.deepEqual(fields.map(row=>row.props.schema.type),['integer','string']);fields[1].props.onChange('next');assert.deepEqual(changed,[2,'next']);assert.ok(!all(tuple).some(row=>row.type==='button'&&text(row)==='Add entry'));
  const object=ui.render(ui.CustomValue,{schema:{type:'object',values:{type:'integer'}},value:{lag:2},label:'settings',datasets:[],onChange:value=>changed=value});const field=all(object).find(row=>row.type===ui.CustomValue);assert.equal(field.props.schema.type,'integer');field.props.onChange(3);assert.deepEqual(changed,{lag:3});
 }finally{ui.cleanup();}
});

test('runtime limits reject fractional, zero, missing and oversized values',()=>{
 assert.equal(customTimeout('300'),300);for(const value of ['',0,-1,1.5,301,'abc'])assert.throws(()=>customTimeout(value));
});

test('integer controls reject unsafe text without rounding it into an accepted argument',()=>{
 for(const raw of ['9007199254740993','-9007199254740993','1.5'])assert.throws(()=>customScalar('integer',raw));
 assert.equal(customScalar('integer','9007199254740991'),Number.MAX_SAFE_INTEGER);assert.equal(customScalar('number','1e20'),1e20);
 const ui=components(),changes=[];try{let tree=ui.render(ui.CustomValue,{schema:{type:'integer'},value:2,label:'count',datasets:[],onChange:value=>changes.push(value)});all(tree).find(row=>row.type==='input').props.onChange({target:{value:'9007199254740993'}});tree=ui.render(ui.CustomValue,{schema:{type:'integer'},value:2,label:'count',datasets:[],onChange:value=>changes.push(value)});assert.deepEqual(changes,[]);assert.ok(text(tree).includes('larger exact integers'));}finally{ui.cleanup();}
});

test('retained output hydration verifies the exact script, definition, source, signature and output identity',async()=>{
 const identity={script_id:'a'.repeat(32),definition_sha256:'b'.repeat(64),source_sha256:'c'.repeat(64),signature_sha256:'d'.repeat(64),outputs_hash:'e'.repeat(64)},full={...identity,status:'succeeded',outputs:{result:0}},calls=[];
 assert.deepEqual(await loadCustomOutput(async path=>{calls.push(path);return full;},identity),full);assert.deepEqual(calls,['/api/research/custom-node-runs/'+identity.script_id]);
 for(const field of ['script_id','definition_sha256','source_sha256','signature_sha256','outputs_hash'])await assert.rejects(()=>loadCustomOutput(async()=>({...full,[field]:'f'.repeat(field==='script_id'?32:64)}),identity),/does not match/);
});

test('custom favorites wait for startup discovery without admitting arbitrary identifiers',()=>{
 assert.deepEqual(pendingCustomFavorites([item.id,item.id,'custom:unknown','source:fred',null]),[item.id]);
});

test('actual import/rescan handlers never run code or add a canvas node automatically',async()=>{
 const prior=globalThis.document;globalThis.document={activeElement:{isConnected:true,focus(){}}};const ui=components(),calls=[],catalogs=[],added=[];
 try{
  const api=async(path,body)=>{calls.push({path,body});return path==='/api/research/runtime'?{ready:false,status:'not_ready'}:path.endsWith('/import')?{...inventory,imported:[descriptor.id],filename:'Feature measures.py'}:inventory;};
  const props={api,inventory:{nodes:[],errors:[],directory:''},onInventory:value=>catalogs.push(value),onClose(){},onAdd:node=>added.push(node)};
  let tree=ui.render(ui.CustomNodesDialog,props);ui.effects();await settle();tree=ui.render(ui.CustomNodesDialog,props);assert.ok(text(tree).includes('isolated research runtime is not ready'));
  const chooser=all(tree).find(row=>row.type==='input'&&row.props.type==='file');await chooser.props.onChange({target:{files:[file('Feature measures.py',code)]}});
  tree=ui.render(ui.CustomNodesDialog,props);assert.ok(text(tree).includes(code));assert.equal(calls.filter(call=>call.body).length,0);
  await all(tree).find(row=>row.type==='button'&&text(row)==='Import custom node').props.onClick();
  tree=ui.render(ui.CustomNodesDialog,props);assert.deepEqual(calls.find(call=>call.path.endsWith('/import')).body,{filename:'Feature measures.py',code,replace:false});assert.equal(added.length,0);assert.equal(catalogs.at(-1).nodes[0].id,descriptor.id);assert.ok(!text(tree).includes(code));
  await all(tree).find(row=>row.type==='button'&&text(row)==='Rescan folder').props.onClick();assert.equal(calls.filter(call=>call.path==='/api/research/custom-nodes').length,2);assert.ok(calls.every(call=>['/api/research/custom-nodes','/api/research/custom-nodes/import','/api/research/runtime'].includes(call.path)));
  all(tree).find(row=>row.type==='button'&&text(row)==='Add node').props.onClick();assert.equal(added[0].id,descriptor.id);
 }finally{ui.cleanup();globalThis.document=prior;}
});

test('out-of-order file reads cannot replace the last selected custom source',async()=>{
 const prior=globalThis.document;globalThis.document={activeElement:null};const ui=components();try{
  const props={api:async path=>path==='/api/research/runtime'?{ready:true}:inventory,inventory,onInventory(){},onClose(){},onAdd(){}};
  let tree=ui.render(ui.CustomNodesDialog,props);ui.effects();await settle();tree=ui.render(ui.CustomNodesDialog,props);let release;
  const first=file('first.py','def first():return 1');first.arrayBuffer=()=>new Promise(resolve=>release=resolve);
  const chooser=all(tree).find(row=>row.type==='input'&&row.props.type==='file'),pending=chooser.props.onChange({target:{files:[first]}});
  await chooser.props.onChange({target:{files:[file('second.py','def second():return 2')]}});release(new TextEncoder().encode('def first():return 1').buffer);await pending;
  tree=ui.render(ui.CustomNodesDialog,props);assert.ok(text(tree).includes('second.py'));assert.ok(!text(tree).includes('first.py'));
 }finally{ui.cleanup();globalThis.document=prior;}
});

test('an import error retains staged source and replacing an existing filename requires explicit selection',async()=>{
 const prior=globalThis.document;globalThis.document={activeElement:null};const ui=components(),calls=[];try{
  let fail=true;const props={api:async(path,body)=>{if(path.endsWith('/import')){calls.push(body);if(fail)throw Error('A file with this name already exists.');}return path==='/api/research/runtime'?{ready:true}:inventory;},inventory,onInventory(){},onClose(){},onAdd(){}};
  let tree=ui.render(ui.CustomNodesDialog,props);ui.effects();await settle();tree=ui.render(ui.CustomNodesDialog,props);
  await all(tree).find(row=>row.type==='input'&&row.props.type==='file').props.onChange({target:{files:[file('Feature measures.py',code)]}});
  tree=ui.render(ui.CustomNodesDialog,props);await all(tree).find(row=>row.type==='button'&&text(row)==='Import custom node').props.onClick();tree=ui.render(ui.CustomNodesDialog,props);
  assert.ok(text(tree).includes(code));assert.ok(text(tree).includes('already exists'));assert.equal(calls[0].replace,false);
  all(tree).find(row=>row.type==='input'&&row.props.type==='checkbox').props.onChange({target:{checked:true}});tree=ui.render(ui.CustomNodesDialog,props);fail=false;
  await all(tree).find(row=>row.type==='button'&&text(row)==='Import custom node').props.onClick();assert.equal(calls[1].replace,true);
 }finally{ui.cleanup();globalThis.document=prior;}
});

test('HTTP 200 with no imported nodes never reports success or clears the reviewed source',async()=>{
 const prior=globalThis.document;globalThis.document={activeElement:null};
 try{for(const importErrors of [[],[{filename:'Feature measures.py',function:'features',message:'Unsupported annotation'}]]){
  const ui=components();try{
   const props={api:async path=>path==='/api/research/runtime'?{ready:true}:path.endsWith('/import')?{...inventory,imported:[],import_errors:importErrors}:inventory,inventory,onInventory(){},onClose(){},onAdd(){assert.fail('Import must not add a canvas node');}};
   let tree=ui.render(ui.CustomNodesDialog,props);ui.effects();await settle();tree=ui.render(ui.CustomNodesDialog,props);
   await all(tree).find(row=>row.type==='input'&&row.props.type==='file').props.onChange({target:{files:[file('Feature measures.py',code)]}});tree=ui.render(ui.CustomNodesDialog,props);
   await all(tree).find(row=>row.type==='button'&&text(row)==='Import custom node').props.onClick();tree=ui.render(ui.CustomNodesDialog,props);
   assert.ok(text(tree).includes('The source was not imported.'));assert.ok(text(tree).includes(code));assert.ok(!text(tree).includes('Imported Feature measures.py'));
   if(importErrors.length)assert.ok(text(tree).includes('Unsupported annotation'));
  }finally{ui.cleanup();}
 }}finally{globalThis.document=prior;}
});

test('untyped nested JSON edits preserve the rest of the argument object',()=>{
 const ui=components();try{
  let changed;const original={nested:{count:2},unchanged:'yes'},tree=ui.render(ui.CustomValue,{schema:{type:'json'},value:original,label:'options',datasets:[],onChange:value=>changed=value});
  const editor=all(tree).find(row=>typeof row.type==='function');assert.ok(editor);editor.props.onChange(['value','nested','count'],7);
  assert.deepEqual(changed,{nested:{count:7},unchanged:'yes'});assert.deepEqual(original,{nested:{count:2},unchanged:'yes'});
 }finally{ui.cleanup();}
});

test('retained custom scalar and structured outputs have readable primary views',()=>{
 const ui=components();try{const tree=ui.render(ui.CustomResult,{definition:descriptor.definition,output:{outputs:{score:0,rows:[{symbol:'001',value:2},{symbol:'002',value:3}]},script_id:'b'.repeat(32)}});assert.ok(text(tree).includes('Retained custom-node output'));assert.ok(all(tree).some(row=>row.type==='table'));assert.ok(text(tree).includes('001'));assert.ok(text(tree).includes('score'));}finally{ui.cleanup();}
});

test('unsafe declared integer previews never display a rounded value, including complete-output details',()=>{
 const ui=components();try{
  const rounded=Number('9007199254740993'),output={outputs:{count:rounded,rows:[{value:rounded}],number:1e20},result:{count:rounded},script_id:'b'.repeat(32),output_artifacts:{count:{id:'c'.repeat(32)},rows:{id:'d'.repeat(32)}}};
  const definition={name:'Exact integers',outputs:[{name:'count',schema:{type:'integer'}},{name:'rows',schema:{type:'array',items:{type:'object',values:{type:'integer'}}}},{name:'number',schema:{type:'number'}}]};
  const tree=ui.render(ui.CustomResult,{definition,output}),content=text(tree);
  assert.ok(content.includes('Preview withheld'));assert.ok(!content.includes(String(rounded)));assert.ok(content.includes('100000000000000000000'));
  const links=all(tree).filter(row=>row.type==='a');assert.deepEqual(links.map(row=>row.props.href),['/api/research/artifacts/'+'b'.repeat(32)+'/'+'c'.repeat(32),'/api/research/artifacts/'+'b'.repeat(32)+'/'+'d'.repeat(32)]);
  assert.ok(content.includes('Run identity'));assert.ok(!content.includes('Run and complete output'));
 }finally{ui.cleanup();}
});
