import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {emptyGraph,createNode,clone,addEdge} from '../src/model.js';
import {buildLibrary} from '../src/library.js';
import {inputPorts,outputPorts} from '../src/ports.js';
import {looseOrigin,compatibleNodes,connectedInsertion} from '../src/connections.js';

const root=fileURLToPath(new URL('../../../',import.meta.url));
const result=spawnSync('python',['-c','import json;from quantlab.service import Service;from quantlab.native import definitions;from quantlab.research_graphs import capabilities;print(json.dumps({"catalog":Service.catalog(None),"methods":definitions(),"caps":capabilities()}))'],{cwd:root,encoding:'utf8',timeout:20000});
assert.equal(result.status,0,result.stderr);
const {catalog,methods,caps}=JSON.parse(result.stdout),items=buildLibrary(catalog,methods),byId=id=>items.find(item=>item.id===id);
const make=item=>createNode(emptyGraph(),item.operation,item.request,item.name,{x:40,y:70});
const source=()=>make(byId('source:usgs_earthquakes'));
const origin=(created,handleId='dataset',handleType='source',advanced=false)=>looseOrigin(created.graph,{nodeId:created.nodeId,handleId,handleType},caps,advanced);

test('loose data output offers every real plot preset and only data-bindable analysis',()=>{
 const created=source(),before=clone(created.graph),start=origin(created),choices=compatibleNodes(items,created.graph,start,caps);
 assert.equal(choices.filter(item=>item.operation==='plot').length,34);
 assert.ok(choices.some(item=>item.id==='method:factor_model'));
 assert.ok(!choices.some(item=>item.id==='method:pricing'));
 assert.ok(!choices.some(item=>item.id==='source:fred'));
 assert.ok(!choices.some(item=>item.id==='dataset'));
 assert.equal(choices.find(item=>item.id==='method:factor_model').request.research_selection.dataset_id,null);
 assert.deepEqual(created.graph,before);
});

test('composite plot insertion creates one symbolic identity edge and reserves all identity fields',()=>{
 const created=source(),before=clone(created.graph),start=origin(created),item=compatibleNodes(items,created.graph,start,caps).find(item=>item.id==='plot:globe');
 const inserted=connectedInsertion(created.graph,item,start,'plot_data',{x:450,y:170},caps);
 assert.equal(inserted.graph.nodes.length,2);assert.equal(inserted.graph.edges.length,1);assert.equal(inserted.needsPath,false);
 assert.deepEqual(inserted.connection,{from:{node:created.nodeId,port:'dataset'},to:{node:inserted.nodeId,port:'plot_data'}});
 const plot=inserted.graph.nodes.find(node=>node.id===inserted.nodeId);
 assert.equal(plot.request.spec.type,'globe');assert.equal(plot.request.spec.options.projection,'globe');
 for(const field of ['dataset_id','records_hash','raw_hash'])assert.equal(plot.request.spec[field],null);
 assert.throws(()=>addEdge(inserted.graph,{from:{node:created.nodeId,port:'dataset_id'},to:{node:inserted.nodeId,port:'spec.dataset_id'}}),/already has a connection/);
 assert.deepEqual(inserted.graph.layout.nodes[inserted.nodeId],{x:450,y:170});assert.deepEqual(created.graph,before);
});

test('ambiguous NDVI and join inputs require an explicit port without creating a graph mutation',()=>{
 const created=source(),start=origin(created),before=clone(created.graph),choices=compatibleNodes(items,created.graph,start,caps);
 const ndvi=choices.find(item=>item.id==='ndvi'),join=choices.find(item=>item.id==='asof');
 assert.deepEqual(ndvi.connectionPorts.map(port=>port.port),['params.red_dataset_id','params.nir_dataset_id','params.scl_dataset_id']);
 assert.equal(join.connectionPorts.length,2);
 assert.throws(()=>connectedInsertion(created.graph,ndvi,start,undefined,{x:500,y:100},caps),/explicitly compatible port/);
 const added=connectedInsertion(created.graph,ndvi,start,'params.nir_dataset_id',{x:500,y:100},caps);
 assert.equal(added.graph.edges[0].to.port,'params.nir_dataset_id');
 assert.equal(added.graph.nodes[1].request.params.red_dataset_id,null);
 assert.deepEqual(created.graph,before);
});

test('dragging from an empty target offers typed sources and connects in the correct direction',()=>{
 const created=make(byId('plot:scatter')),start=origin(created,'plot_data','target'),choices=compatibleNodes(items,created.graph,start,caps);
 const data=choices.find(item=>item.id==='source:usgs_earthquakes');
 assert.ok(data);assert.ok(!choices.some(item=>item.id==='method:pricing'));
 assert.deepEqual(data.connectionPorts.map(port=>port.port),['dataset']);
 const inserted=connectedInsertion(created.graph,data,start,'dataset',{x:400,y:80},caps);
 assert.deepEqual(inserted.graph.edges,[{from:{node:inserted.nodeId,port:'dataset'},to:{node:created.nodeId,port:'plot_data'}}]);
 const prepare=make(byId('rolling')),target=origin(prepare,'dataset_id','target',true),advanced=compatibleNodes(items,prepare.graph,target,caps,true).find(item=>item.id==='source:fred');
 assert.deepEqual(advanced.connectionPorts.map(port=>port.port),['dataset','dataset_id']);
});

test('occupied inputs, changed source requests and incompatible choices cannot be silently replaced',()=>{
 const target=make(byId('plot:line'));target.graph.nodes[0].request.spec.records_hash='a'.repeat(64);
 assert.throws(()=>origin(target,'plot_data','target'),/Clear the input/);
 const created=source(),start=origin(created),changed=clone(created.graph);
 changed.nodes[0].request.params.start_time='2024-02-01';
 assert.throws(()=>compatibleNodes(items,changed,start,caps),/origin changed/);
 assert.throws(()=>connectedInsertion(created.graph,byId('method:pricing'),start,'plot_data',{x:400,y:80},caps),/explicitly compatible port/);
 assert.equal(created.graph.nodes.length,1);assert.deepEqual(created.graph.edges,[]);
 assert.equal(looseOrigin(created.graph,{nodeId:created.nodeId,handleId:'not_a_port',handleType:'source'},caps,false),null);
});

test('JSON result paths remain explicit and cancellation leaves source graph and clocks unchanged',()=>{
 const created=make(byId('method:pricing')),start=origin(created,'result'),before=clone(created.graph);
 const generic=compatibleNodes(items,created.graph,start,caps,false);
 assert.ok(generic.some(item=>item.operation==='display'));
 assert.ok(generic.every(item=>item.connectionPorts.every(port=>['any','value','json'].includes(port.type))));
 assert.ok(!generic.some(item=>item.id==='method:pricing'));
 const candidate=compatibleNodes(items,created.graph,start,caps,true).find(item=>item.id==='method:pricing');
 assert.ok(candidate.connectionPorts.some(port=>port.port==='params.spot'));
 const pending=connectedInsertion(created.graph,candidate,start,'params.spot',{x:450,y:70},caps,true);
 assert.equal(pending.needsPath,true);assert.deepEqual(pending.graph.edges,[]);assert.deepEqual(created.graph,before);
 const chosen=connectedInsertion(created.graph,candidate,start,'params.spot',{x:450,y:70},caps,true,['price']);
 assert.equal(chosen.needsPath,false);assert.deepEqual(chosen.graph.edges[0].from.path,['price']);
 assert.equal(chosen.graph.nodes[1].request.params.spot,null);
 assert.equal(chosen.graph.nodes[1].request.params.rate,before.nodes[0].request.params.rate);
 assert.deepEqual(created.graph,before);
});

test('socket descriptors remain the actual capability contract after extraction',()=>{
 const data=source().graph.nodes[0];
 assert.deepEqual(inputPorts(data,caps,false),[]);
 assert.deepEqual(outputPorts(data,caps,false).map(port=>[port.port,port.type]),[['dataset','dataset']]);
 const plot=make(byId('plot:scatter')).graph.nodes[0];
 assert.deepEqual(inputPorts(plot,caps,false).map(port=>[port.port,port.type]),[['plot_data','table']]);
 const script=make(byId('script')).graph.nodes[0];
 assert.ok(outputPorts(script,caps,false).some(port=>port.port==='artifact_id:0'&&port.type==='artifact_id'));
});
