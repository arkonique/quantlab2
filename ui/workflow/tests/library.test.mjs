import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {BUILTINS,eligibleSources,emptyGraph,createNode,validateGraphDocument} from '../src/model.js';
import {GROUPS,PLOT_PRESETS,buildLibrary,filterLibrary,libraryTree,sourceTopic,validFavoriteIds,visibleNodeViewport} from '../src/library.js';

const root=fileURLToPath(new URL('../../../',import.meta.url));
const result=spawnSync('python',['-c','import json; from quantlab.service import Service; from quantlab.native import definitions; from quantlab.plots import TYPES; print(json.dumps({"catalog":Service.catalog(None),"methods":definitions(),"plot_types":sorted(TYPES)}))'],{cwd:root,encoding:'utf8',timeout:20000});
assert.equal(result.status,0,result.stderr);
const inventory=JSON.parse(result.stdout),all=buildLibrary(inventory.catalog,inventory.methods,true),free=buildLibrary(inventory.catalog,inventory.methods);
const ids=items=>items.map(item=>item.id).sort();

test('node library retains every eligible provider and numerical method exactly once',()=>{
 assert.equal(inventory.catalog.length,140);assert.equal(inventory.methods.length,60);
 assert.deepEqual(ids(all.filter(item=>item.source)),eligibleSources(inventory.catalog,true).map(source=>'source:'+source.id).sort());
 assert.equal(all.find(item=>item.id==='dataset').group,'Sources');
 assert.deepEqual(ids(all.filter(item=>item.group==='Finance')),inventory.methods.map(method=>'method:'+method.id).sort());
 assert.equal(new Set(ids(all)).size,all.length);
 assert.ok(all.every(item=>item.path.length===2&&item.path.every(label=>typeof label==='string'&&label.trim())));
});

test('all 34 visualization presets cover real plot types and retain distinct table options',()=>{
 const plots=all.filter(item=>item.operation==='plot');
 assert.equal(plots.length,34);assert.equal(PLOT_PRESETS.length,34);
 assert.deepEqual([...new Set(plots.map(item=>item.request.spec.type))].sort(),inventory.plot_types);
 assert.equal(plots.find(item=>item.id==='plot:table_sorted').request.spec.options.sort_x,true);
 assert.equal(plots.find(item=>item.id==='plot:table_summary').request.spec.options.aggregation,'mean');
 const base=structuredClone(BUILTINS.find(item=>item.id==='plot'));
 for(const item of plots){assert.equal(item.request.spec.schema,'quantlab2.plot.v1');assert.deepEqual(item.request.spec.mappings,{});
  assert.equal(item.request.spec.dataset_id,null);assert.equal(item.request.spec.records_hash,null);
  validateGraphDocument(createNode(emptyGraph(),item.operation,item.request,item.name).graph);
 }
 const line=plots.find(item=>item.id==='plot:line');line.request.spec.mappings.x=['date'];
 assert.deepEqual(plots.find(item=>item.id==='plot:scatter').request.spec.mappings,{});
 assert.deepEqual(BUILTINS.find(item=>item.id==='plot'),base);
 assert.equal(plots.find(item=>item.id==='plot:globe').request.spec.options.projection,'globe');
 delete line.request.spec.mappings.x;
});

test('semantic topic folders distinguish news, shipping, traffic, weather and analysis disciplines',()=>{
 for(const [id,topic]of [['guardian','News & intelligence'],['sec_edgar','Company filings & fundamentals'],['imf_portwatch','Shipping & trade'],['barentswatch_ais','Shipping & trade'],['caltrans','Road traffic & mobility'],['opensky','Aviation'],['open_meteo','Weather & climate'],['planetary_computer','Satellite imagery & geospatial']])
  assert.equal(all.find(item=>item.id==='source:'+id)?.path[1],topic,id);
 for(const method of inventory.methods)assert.equal(all.find(item=>item.id==='method:'+method.id).path[1],method.category||'Other analysis');
 assert.equal(sourceTopic({id:'new_feed',category:'News / specialist research'}),'News & intelligence');
 assert.equal(sourceTopic({id:'unfamiliar_topic',category:'Acoustic observations'}),'Acoustic observations');
});

test('hierarchical category counts partition the library without duplicate leaves',()=>{
 const tree=libraryTree(all),leaves=tree.flatMap(group=>group.children.flatMap(topic=>topic.items));
 assert.deepEqual(ids(leaves),ids(all));assert.equal(tree.reduce((count,group)=>count+group.count,0),all.length);
 assert.deepEqual(tree.map(group=>group.id),GROUPS.filter(([group])=>all.some(item=>item.group===group)).map(([group])=>group));
 for(const group of tree)assert.equal(group.count,group.children.reduce((count,topic)=>count+topic.count,0));
 for(const topic of tree.find(group=>group.id==='Visualize').children)for(const item of topic.items){
  if(item.operation==='plot')assert.ok(item.request.spec.type);
  else assert.equal(item.operation,'display');
 }
});

test('search matches category breadcrumbs, multiword aliases and exact provider names',()=>{
 assert.ok(filterLibrary(free,{query:'news guardian'}).some(item=>item.id==='source:guardian'));
 assert.equal(filterLibrary(free,{query:'FRED'})[0].id,'source:fred');
 assert.deepEqual(ids(filterLibrary(free,{query:'3d scatter'})),['plot:scatter3d']);
 assert.ok(filterLibrary(free,{query:'2d plots'}).some(item=>item.id==='plot:line'));
 assert.ok(filterLibrary(free,{query:'forex',category:'Finance'}).some(item=>item.method.category==='Currency risk'));
 assert.deepEqual(filterLibrary(free,{query:'globe',category:'Finance'}),[]);
 assert.deepEqual(filterLibrary(free,{query:'nonexistent_node_92864'}),[]);
});

test('free/BYO visibility and favorites cannot resurrect hidden or unknown nodes',()=>{
 const expected=eligibleSources(inventory.catalog),actual=free.filter(item=>item.source);
 assert.equal(actual.filter(item=>item.source.free_tier===true).length,133);assert.deepEqual(actual.map(item=>item.source.id).sort(),expected.map(source=>source.id).sort());
 assert.ok(actual.some(item=>item.source.id==='custom_rest'&&item.source.free_tier===null));
 const paid=all.find(item=>item.source?.free_tier===false);assert.ok(paid);
 assert.deepEqual(filterLibrary(free,{favorites:[paid.id]}),[]);
 assert.deepEqual(validFavoriteIds(['source:guardian','source:guardian',paid.id,'__proto__','source:unknown',null,{id:'plot:line'}],all),['source:guardian',paid.id]);
 assert.deepEqual(validFavoriteIds({nodes:['plot:line']},all),[]);
 assert.equal(filterLibrary(free,{favorites:['plot:line']})[0].request.spec.type,'line');
});

test('source and method defaults retain exact contracts and caller inventories stay unchanged',()=>{
 const before=structuredClone(inventory),sample=buildLibrary(inventory.catalog,inventory.methods,true);
 const source=sample.find(item=>item.id==='source:fred');source.request.params.series='CHANGED';
 const method=sample.find(item=>item.operation==='model');method.request.params.extra_test=true;
 assert.deepEqual(inventory,before);
 assert.equal(sample.find(item=>item.id==='source:guardian').request.source_id,'guardian');
 assert.deepEqual(sample.find(item=>item.id==='dataset').request,{dataset_id:null});
});

test('new node reveal pans only enough after Inspector reduces the visible canvas',()=>{
 const viewport={x:90,y:-30,zoom:1},canvas={left:504,top:280,width:393,height:370},node={left:878,top:432,width:245,height:190};
 const before=structuredClone({viewport,canvas,node}),next=visibleNodeViewport(viewport,canvas,node);
 assert.deepEqual(next,{x:-160,y:-30,zoom:1});
 const moved={...node,left:node.left+next.x-viewport.x,top:node.top+next.y-viewport.y};
 assert.ok(moved.left>=canvas.left+24&&moved.left+moved.width<=canvas.left+canvas.width-24);
 assert.deepEqual(visibleNodeViewport(next,canvas,moved),next);
 assert.deepEqual({viewport,canvas,node},before);
 const graph=createNode(emptyGraph(),'plot',{},'Test',{x:878,y:432}).graph,coordinates=structuredClone(graph.layout.nodes);
 graph.layout.viewport=next;assert.deepEqual(graph.layout.nodes,coordinates);
});

test('reveal keeps zoom, handles each clipped edge and reduces padding before clipping',()=>{
 const viewport={x:7,y:11,zoom:1.6},canvas={left:100,top:50,width:400,height:300};
 for(const [node,dx,dy]of [
  [{left:150,top:100,width:200,height:100},0,0],
  [{left:70,top:100,width:200,height:100},54,0],
  [{left:400,top:100,width:200,height:100},-124,0],
  [{left:150,top:20,width:200,height:100},0,54],
  [{left:150,top:300,width:200,height:100},0,-74]
 ])assert.deepEqual(visibleNodeViewport(viewport,canvas,node),{x:viewport.x+dx,y:viewport.y+dy,zoom:viewport.zoom});
 const tight={left:0,top:0,width:260,height:220},node={left:200,top:180,width:245,height:200};
 const moved=visibleNodeViewport(viewport,tight,node);
 assert.equal(node.left+moved.x-viewport.x,7.5);assert.equal(node.top+moved.y-viewport.y,10);assert.equal(moved.zoom,viewport.zoom);
 const oversized=visibleNodeViewport(viewport,tight,{left:400,top:400,width:500,height:500});
 assert.equal(400+oversized.x-viewport.x,24);assert.equal(400+oversized.y-viewport.y,22);assert.equal(oversized.zoom,viewport.zoom);
 assert.deepEqual(visibleNodeViewport(viewport,{...canvas,width:0},{left:0,top:0,width:245,height:200}),viewport);
 assert.throws(()=>visibleNodeViewport({...viewport,zoom:NaN},canvas,node),/Invalid viewport bounds/);
});
