"""Explorer UI events against a synthetic DOM and renderer stubs.

Pure transforms and real decoders are checked in test_explorer_ui. This file
checks lifecycle, controls and artifact bytes, not GPU output or browser layout.
"""
import json
import shutil
import subprocess
import unittest

from tests.test_data_source_ui import HARNESS as SOURCE_HARNESS, ROOT
from tests.test_explorer_ui import rgb_tiff_fixture

DOM = SOURCE_HARNESS[SOURCE_HARNESS.index('const decode='):SOURCE_HARNESS.index('const requests=')]
HARNESS = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
''' + DOM + r'''
const blobs=new Map(),downloads=[],plots=[],maps=[],requests=[],timers=new Set(),resizeObservers=[];let pendingPlot=null,pendingBlob=null,apiHandler,delayMapLoad=false,mapBox={width:500,height:300};
Object.defineProperty(Element.prototype,'classList',{get(){const node=this;return {toggle(name,on){const words=new Set((node.className||'').split(/\s+/).filter(Boolean));if(on)words.add(name);else words.delete(name);node.className=[...words].join(' ');}};}});
Element.prototype.remove=function(){if(this.parentElement){const parent=this.parentElement;parent.children=parent.children.filter(n=>n!==this);this.parentElement=null;}};
Element.prototype.click=function(){if(this.tagName==='a')downloads.push({name:this.getAttribute('download'),blob:blobs.get(this.getAttribute('href'))});};
Element.prototype.getContext=function(){const canvas=this;if(!this.ctx)this.ctx={createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4),width:w,height:h}),putImageData:image=>canvas.pixels=image.data,getImageData:()=>({data:canvas.pixels||new Uint8ClampedArray(canvas.width*canvas.height*4)}),drawImage(){},fillRect(){},fillText(){}};return this.ctx;};
Element.prototype.toBlob=function(callback){if(pendingBlob){pendingBlob.callback=callback;pendingBlob.ready.resolve();}else callback(new Blob(['synthetic-canvas-png'],{type:'image/png'}));};
Element.prototype.getBoundingClientRect=function(){return {left:0,top:0,width:this.width||200,height:this.height||100};};
document.createElement=tag=>{const n=new Element(tag);n.style={};return n;};document.head=new Element('head');document.documentElement=new Element('html');document.documentElement.dataset.theme='light';
class ImageStub{constructor(){this.width=this.naturalWidth=100;this.height=this.naturalHeight=50;}set src(value){this._src=value;queueMicrotask(()=>this.onload?.());}}
class ImageDataStub{constructor(data,width,height){this.data=data;this.width=width;this.height=height;}}
class MapStub{constructor(options){this.options=options;this.sources={};this.layers=[];this.events={};this.ready=false;this.canvas=document.createElement('canvas');this.canvas.width=500;this.canvas.height=300;this.canvas.getBoundingClientRect=options.container.getBoundingClientRect=()=>({left:0,top:0,...mapBox});maps.push(this);}once(name,work){const callback=()=>{if(name==='load')this.ready=true;work();};if(name==='idle'||name==='load'&&!delayMapLoad)queueMicrotask(callback);this.events[name]=callback;}on(name,work){this.events[name]=work;}addControl(){}addSource(id,source){this.sources[id]=source;}addLayer(layer){this.layers.push(layer);}remove(){this.removed=true;}resize(){assert.equal(this.ready,true,'Map projection must be initialized before resizing');this.resizeCalls=(this.resizeCalls||0)+1;this.canvas.width=mapBox.width;this.canvas.height=mapBox.height;}fitBounds(value,options){assert.ok(options.padding*2<mapBox.width&&options.padding*2<mapBox.height,'Map fit must leave usable space inside the actual canvas');this.bounds=value;this.fitOptions=options;}flyTo(){}getMaxZoom(){return 16;}getCanvas(){return this.canvas;}loaded(){return this.ready;}queryRenderedFeatures(){return [];}}
const Plotly={newPlot:async(target,data,layout,config)=>{plots.push({target,data,layout,config});if(pendingPlot)await pendingPlot.promise;},Plots:{resize:async target=>{target.resizeCalls=(target.resizeCalls||0)+1;}},purge:target=>{target.purged=true;},relayout:async()=>{},toImage:async(target,opts)=>opts.format==='svg'?'data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg"><text>exact café</text></svg>'):'data:image/png;base64,AQIDBA=='};
class ResizeObserverStub{constructor(callback){this.callback=callback;resizeObservers.push(this);}observe(target){this.target=target;}disconnect(){this.disconnected=true;}trigger(width,height){this.callback([{target:this.target,contentRect:{width,height}}]);}}
const maplibregl={Map:MapStub,NavigationControl:class{},ScaleControl:class{},Popup:class{},setWorkerUrl:url=>maplibregl.worker=url};
class TestURL extends URL{}TestURL.createObjectURL=blob=>{const id='blob:fixture-'+blobs.size;blobs.set(id,blob);return id;};TestURL.revokeObjectURL=()=>{};
const window={Plotly,maplibregl,QuantLabApp:{navigate:async()=>true}};
const context={window,document,console,Image:ImageStub,ImageData:ImageDataStub,Blob,URL:TestURL,TextEncoder,Uint8Array,Uint8ClampedArray,DataView,ArrayBuffer,structuredClone,AbortController,atob,btoa,setTimeout,clearTimeout,ResizeObserver:ResizeObserverStub,MutationObserver:class{observe(){}disconnect(){}},getComputedStyle:()=>({getPropertyValue:name=>name==='--panel'?'#fffdf9':name==='--text'?'#201c17':'#ee702a'}),fetch:async path=>{assert.match(path,/^\/vendor\/natural-earth\//);return {ok:true,json:async()=>JSON.parse(fs.readFileSync('web/vendor/natural-earth/5.1.1/countries.geojson','utf8'))};}};
Object.defineProperty(context,'localStorage',{get(){throw Error('No browser persistence');}});Object.defineProperty(context,'sessionStorage',{get(){throw Error('No browser persistence');}});
vm.createContext(context);vm.runInContext(fs.readFileSync('web/explorer.js','utf8'),context);
const ex=window.QuantLabExplorer;
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const settle=async()=>{for(let i=0;i<12;i++)await Promise.resolve();await new Promise(setImmediate);};
const metadata=(id,name='Fixture')=>({id,name,source_id:'synthetic',count:3,records_hash:'b'.repeat(64),raw_hash:'c'.repeat(64),fetched_at:'2026-01-01T00:00:00Z',warnings:[],simulated:true});
const a=metadata('a'.repeat(32)),b=metadata('d'.repeat(32),'Other');const snapshots=new Map([[a.id,{dataset:a,records:[{date:'2026-01-01',x:1,y:2,lon:-79,lat:43},{date:'2026-01-02',x:2,y:4,lon:-80,lat:44},{date:'2026-01-03',x:3,y:6,lon:-81,lat:45}]}],[b.id,{dataset:b,records:[{x:10,y:50}]}]]);
apiHandler=async(path,body)=>{requests.push({path,body});if(path==='/api/plots')return body?{id:'saved-1',...body}:[];if(path.endsWith('/raw'))return {dataset:snapshots.get(path.split('/')[3]).dataset,raw:{nested:{rows:[{metric:9},{metric:11}]}}};const data=snapshots.get(path.split('/')[3]);if(data)return data;throw Error('Unexpected fixture API '+path);};
function mount(options={}){document.body.innerHTML='<main id="workspace"></main>';return ex.mount(document.querySelector('#workspace'),{datasets:[a,b],api:(...args)=>apiHandler(...args),...options});}
const savedSpec=(type='globe',mappings={lon:['lon'],lat:['lat']})=>({schema:'quantlab2.plot.v1',dataset_id:a.id,records_hash:a.records_hash,raw_hash:a.raw_hash,collection:'records',collection_path:[],type,mappings,options:{limit:5000}});
function mapField(view,key,path){view.q('#ex-field-'+key).value=String(view.fields.findIndex(field=>JSON.stringify(field.path)===JSON.stringify(path)));return view.q('#ex-field-'+key).fire('change');}
async function chart(view,type='scatter'){view.q('#ex-type').value=type;await view.q('#ex-type').fire('change');for(const [key,path] of Object.entries({x:['x'],y:['y'],lon:['lon'],lat:['lat']}))if(view.q('#ex-field-'+key))await mapField(view,key,path);return view.q('#ex-render').fire('click');}
(async()=>{await eval('(async()=>{'+input.work+'})()');ex.dispose();process.stdout.write(JSON.stringify({ok:true}));})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
'''


@unittest.skipUnless(shutil.which('node'), 'Node.js required')
class ExplorerDOMTests(unittest.TestCase):
    def execute(self, work):
        result = subprocess.run([shutil.which('node'), '-e', HARNESS], input=json.dumps({'work': work}), cwd=ROOT,
                                text=True, capture_output=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_compact_saved_globe_uses_real_renderer_once_and_cannot_save(self):
        self.execute(r'''
const completed=[],errors=[],view=mount({compact:true,onRendered:value=>completed.push(value),onError:error=>errors.push(error.message)});
await settle();assert.equal(requests.length,0);assert.equal(view.snapshot,undefined);
assert.equal(view.q('.page-heading').hidden,true);assert.equal(view.q('.explorer-datasets').parentElement.hidden,true);assert.equal(view.q('.explorer-controls').hidden,true);
await ex.open(a.id,savedSpec());assert.equal(maps.length,1);assert.equal(maps[0].options.style.projection.type,'globe');assert.equal(maps[0].sources.observations.data.features.length,3);
assert.deepEqual(requests.map(row=>row.path),['/api/datasets/'+a.id]);assert.equal(completed.length,1);assert.equal(completed[0].dataset_id,a.id);assert.equal(completed[0].type,'globe');assert.equal(completed[0].quality.plotted,3);assert.equal(errors.length,0);
completed[0].quality.plotted=999;assert.equal(view.result.quality.plotted,3);assert.match(view.q('#ex-provenance').textContent,/2026-01-01T00:00:00Z/);assert.ok(view.q('#ex-provenance').textContent.includes(a.records_hash));assert.match(view.q('#ex-quality').textContent,/3 plotted/);
assert.equal(view.q('#ex-save').hidden,true);assert.equal(view.q('#ex-save').disabled,true);await view.q('#ex-save').fire('click');assert.equal(requests.filter(row=>row.body).length,0);
await view.q('#ex-csv').fire('click');assert.equal(downloads.length,1);assert.match(await downloads[0].blob.text(),/2026-01-01/);
''')

    def test_compact_preview_reports_identity_errors_and_requires_saved_spec(self):
        self.execute(r'''
const errors=[],completed=[],view=mount({compact:true,onError:error=>errors.push(error.message),onRendered:value=>completed.push(value)});
await ex.open(a.id);assert.equal(requests.length,0);assert.match(errors[0],/saved plot specification/);assert.equal(completed.length,0);
await ex.open(a.id,{...savedSpec(),records_hash:'f'.repeat(64)});assert.match(errors[1],/immutable dataset/);assert.equal(view.result,null);assert.equal(maps.length,0);assert.match(view.q('#ex-status').textContent,/immutable dataset/);assert.equal(completed.length,0);
await ex.open(a.id,savedSpec());assert.equal(completed.length,1);assert.equal(view.result.quality.plotted,3);assert.equal(errors.length,2);
''')

    def test_compact_table_is_visible_and_switching_to_chart_hides_duplicate_rows(self):
        self.execute(r'''
const view=mount({compact:true});await ex.open(a.id,savedSpec('table',{}));assert.equal(view.q('.explorer-table-panel').hidden,false);assert.equal(view.q('#ex-chart').hidden,true);assert.equal(view.tableRows.length,3);assert.equal(view.q('#ex-table').querySelectorAll('tbody').length,1);assert.match(view.q('#ex-table-caption').textContent,/1–3 \/ 3/);
await ex.open(a.id,savedSpec('scatter',{x:['x'],y:['y']}));assert.equal(plots.length,1);assert.equal(view.q('#ex-chart').hidden,false);assert.equal(view.q('.explorer-table-panel').hidden,true);assert.deepEqual([...plots[0].data[0].y],[2,4,6]);
''')

    def test_compact_disposal_does_not_report_stale_render_success(self):
        self.execute(r'''
const completed=[],errors=[],view=mount({compact:true,onRendered:value=>completed.push(value),onError:error=>errors.push(error.message)});pendingPlot=deferred();const work=ex.open(a.id,savedSpec('scatter',{x:['x'],y:['y']}));await settle();assert.equal(plots.length,1);assert.equal(completed.length,0);ex.dispose();pendingPlot.resolve();await work;assert.equal(completed.length,0);assert.equal(errors.length,0);assert.equal(plots[0].target.purged,true);
''')

    def test_compact_internal_resize_updates_only_current_renderer_without_api_loads(self):
        self.execute(r'''
const view=mount({compact:true});await ex.open(a.id,savedSpec());const observer=resizeObservers[0];assert.equal(observer.target,view.q('#ex-chart'));const count=requests.length;assert.equal(maps[0].resizeCalls,1);
observer.trigger(420,175);assert.equal(maps[0].resizeCalls,2);assert.equal(requests.length,count);observer.trigger(420,175);assert.equal(maps[0].resizeCalls,2);observer.trigger(0,0);assert.equal(maps[0].resizeCalls,2);
await ex.open(a.id,savedSpec('scatter',{x:['x'],y:['y']}));const afterOpen=requests.length;observer.trigger(390,160);await settle();assert.equal(plots[0].target.resizeCalls,1);assert.equal(requests.length,afterOpen);assert.equal(plots.length,1);
ex.dispose();assert.equal(observer.disconnected,true);observer.trigger(450,200);await settle();assert.equal(maps[0].resizeCalls,2);assert.equal(plots[0].target.resizeCalls,1);assert.equal(requests.length,afterOpen);
''')

    def test_compact_map_waits_for_load_then_applies_early_observer_size_once(self):
        self.execute(r'''
delayMapLoad=true;mapBox={width:330,height:90};a.count=12;snapshots.get(a.id).records=Array.from({length:12},(_,i)=>({lon:125+i,lat:35+i/10}));const completed=[],errors=[],view=mount({compact:true,onRendered:value=>completed.push(value),onError:error=>errors.push(error.message)});
const work=ex.open(a.id,savedSpec());await settle();assert.equal(maps.length,1);const observer=resizeObservers[0];observer.trigger(330,90);assert.equal(maps[0].resizeCalls,undefined);assert.equal(completed.length,0);assert.equal(errors.length,0);
maps[0].events.load();await work;assert.equal(maps[0].resizeCalls,1);assert.equal(maps[0].canvas.height,90);assert.equal(maps[0].sources.observations.data.features.length,12);assert.equal(completed[0].quality.plotted,12);assert.equal(errors.length,0);observer.trigger(330,90);assert.equal(maps[0].resizeCalls,1);assert.deepEqual(requests.map(row=>row.path),['/api/datasets/'+a.id]);
''')

    def test_map_fit_padding_is_bounded_by_actual_canvas_and_zero_area_is_explicit(self):
        self.execute(r'''
const errors=[],completed=[],view=mount({compact:true,onError:error=>errors.push(error.message),onRendered:value=>completed.push(value)});mapBox={width:330,height:27};await ex.open(a.id,savedSpec());assert.equal(maps[0].fitOptions.padding,4);assert.ok(maps[0].fitOptions.padding*2<27);assert.equal(completed.length,1);assert.equal(errors.length,0);
window.proj4=require('./web/vendor/proj4/2.23.0/proj4.js');const bytes=Uint8Array.from([137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82,0,0,0,2,0,0,0,2]),originalRecords=snapshots.get(a.id).records,original=apiHandler;
snapshots.get(a.id).records=[{record_type:'satellite_image',georeferencing:{crs:'EPSG:4326',gdal_geotransform:[-80,1,0,45,0,-1]}}];apiHandler=async(path,body)=>path.endsWith('/raw')?{dataset:a,raw:{image_base64:Buffer.from(bytes).toString('base64')}}:original(path,body);
await ex.open(a.id,{...savedSpec('raster',{}),options:{limit:5000,raster_map:true}});assert.ok(view.result,view.q('#ex-status').textContent);assert.ok(maps[1].sources['raster-pixels']);assert.equal(maps[1].fitOptions.padding,4);assert.equal(completed.length,2);assert.equal(errors.length,0);
snapshots.get(a.id).records=originalRecords;mapBox={width:330,height:0};await ex.open(a.id,savedSpec());assert.equal(view.result,null);assert.match(errors[0],/no visible area/);assert.match(view.q('#ex-status').textContent,/Expand the result panel/);assert.equal(completed.length,2);
''')

    def test_render_field_changes_quality_and_save_send_complete_hash_bound_spec(self):
        self.execute(r'''
const view=mount();await settle();assert.equal(view.snapshot.dataset.id,a.id);await chart(view);assert.equal(plots.length,1);assert.deepEqual([...plots[0].data[0].y],[2,4,6]);assert.match(view.q('#ex-quality').textContent,/3 plotted/);assert.equal(view.q('#ex-save').disabled,false);await view.q('#ex-save').fire('click');const posted=requests.find(r=>r.path==='/api/plots'&&r.body);assert.equal(posted.body.spec.dataset_id,a.id);assert.equal(posted.body.spec.records_hash,a.records_hash);assert.equal(posted.body.spec.schema,'quantlab2.plot.v1');assert.ok(!JSON.stringify(posted.body).includes('api_key'));view.q('[data-option="title"]').value='Changed';await view.q('[data-option="title"]').fire('change');assert.equal(view.q('#ex-save').disabled,true);assert.equal(view.q('#ex-csv').disabled,true);assert.match(view.q('#ex-status').textContent,/Render to update/);
''')

    def test_plot_render_busy_controls_and_navigation_discard_old_completion(self):
        self.execute(r'''
const view=mount();await settle();pendingPlot=deferred();const work=chart(view);await settle();assert.equal(view.q('#ex-dataset').disabled,true);assert.equal(view.q('#ex-render').disabled,true);await ex.open(b.id);await settle();assert.equal(view.snapshot.dataset.id,b.id);pendingPlot.resolve();await work;assert.equal(view.snapshot.dataset.id,b.id);assert.equal(view.result,null);assert.equal(view.q('#ex-save').disabled,true);assert.ok(!view.q('#ex-status').textContent.includes('Rendered scatter'));
''')

    def test_failed_render_clears_old_artifacts_and_allows_retry(self):
        self.execute(r'''
const view=mount();await settle();await chart(view);await mapField(view,'y',['date']);await view.q('#ex-render').fire('click');assert.equal(view.result,null);assert.equal(view.q('#ex-chart').children.length,0);assert.equal(view.q('#ex-save').disabled,true);assert.match(view.q('#ex-status').textContent,/No compatible/);await mapField(view,'y',['y']);await view.q('#ex-render').fire('click');assert.equal(view.result.rows.length,3);assert.equal(view.q('#ex-save').disabled,false);
''')

    def test_raw_nested_collections_use_explicit_paths_without_external_fetch(self):
        self.execute(r'''
const original=apiHandler;apiHandler=async(path,body)=>{const response=await original(path,body);if(path.endsWith('/raw'))response.raw=JSON.stringify(response.raw);return response;};const view=mount();await settle();await view.q('#ex-raw').fire('click');assert.equal(typeof view.retainedRaw,'string');assert.equal(view.collections.length,2);view.q('#ex-collection').value='1';await view.q('#ex-collection').fire('change');view.q('#ex-type').value='histogram';await view.q('#ex-type').fire('change');await mapField(view,'y',['metric']);await view.q('#ex-render').fire('click');assert.deepEqual([...plots.at(-1).data[0].x],[9,11]);assert.equal(view.spec.collection,'raw');assert.deepEqual([...view.spec.collection_path],['nested','rows']);assert.equal(view.spec.raw_hash,a.raw_hash);
''')

    def test_map_and_globe_use_local_styles_real_sources_and_projection(self):
        self.execute(r'''
const view=mount();await settle();await chart(view,'globe');assert.equal(maps.length,1);assert.equal(maps[0].options.style.projection.type,'globe');assert.equal(maps[0].fitOptions.maxZoom,1.25);assert.equal(maps[0].options.maxZoom,16);assert.match(maplibregl.worker,/^\/vendor\/maplibre\/5\.24\.1\/maplibre-gl-csp-worker\.js$/);assert.equal(maps[0].sources.observations.data.features.length,3);assert.equal(maps[0].options.canvasContextAttributes.preserveDrawingBuffer,true);assert.ok(!JSON.stringify(maps[0].options.style).includes('https://'));await chart(view,'map');assert.equal(maps[0].removed,true);assert.equal(maps[1].options.style.projection.type,'mercator');assert.equal(maps[1].fitOptions.maxZoom,10);
''')

    def test_spec_csv_and_svg_downloads_preserve_content_in_memory(self):
        self.execute(r'''
const view=mount();await settle();await chart(view);await view.q('#ex-spec').fire('click');await view.q('#ex-csv').fire('click');await view.q('#ex-svg').fire('click');assert.equal(downloads.length,3);const spec=JSON.parse(await downloads[0].blob.text());assert.equal(spec.records_hash,a.records_hash);const csv=await downloads[1].blob.text();assert.match(csv,/"\/x"/);assert.match(csv,/"2026-01-01","1","2"/);assert.equal(await downloads[2].blob.text(),'<svg xmlns="http://www.w3.org/2000/svg"><text>exact café</text></svg>');
''')

    def test_save_and_png_do_not_publish_stale_completions(self):
        self.execute(r'''
const view=mount();await settle();await chart(view);const held=deferred(),original=apiHandler;apiHandler=async(path,body)=>path==='/api/plots'&&body?held.promise:original(path,body);const saving=view.q('#ex-save').fire('click');await settle();await ex.open(b.id);held.resolve({id:'old-saved'});await saving;assert.equal(view.snapshot.dataset.id,b.id);assert.notEqual(view.savedReceipt?.id,'old-saved');await ex.open(a.id);await chart(view);pendingBlob={ready:deferred()};const exporting=view.q('#ex-png').fire('click');await pendingBlob.ready.promise;await ex.open(b.id);pendingBlob.callback(new Blob(['old-png']));await exporting;assert.equal(downloads.length,0);assert.equal(view.snapshot.dataset.id,b.id);
''')

    def test_native_rgb_tiff_without_geokeys_decodes_actual_pixels_in_ui(self):
        self.execute("""
window.GeoTIFF=require('./web/vendor/geotiff/3.0.5/geotiff.js');const bytes=Buffer.from(%s),record={record_type:'satellite_image',image_sha256:require('node:crypto').createHash('sha256').update(bytes).digest('hex')};snapshots.set(a.id,{dataset:a,records:[record]});const original=apiHandler,retained=JSON.stringify({image_base64:bytes.toString('base64')});apiHandler=async(path,body)=>path.endsWith('/raw')?{dataset:a,raw:retained}:original(path,body);const view=mount();await settle();assert.equal(view.q('#ex-type').value,'image');view.q('[data-option="raster_rgb"]').checked=true;await view.q('[data-option="raster_rgb"]').fire('change');await view.q('#ex-render').fire('click');assert.ok(view.result,view.q('#ex-status').textContent);assert.equal(view.retainedRaw,retained);assert.equal(view.snapshot.dataset.raw_hash,a.raw_hash);assert.equal(view.raster.crs,null);assert.equal(view.raster.transform,null);assert.deepEqual([...view.canvas.pixels],[0,128,255,255,255,39,0,255]);assert.match(view.q('#ex-quality-detail').textContent,/native pixel view only/);
""" % json.dumps(list(rgb_tiff_fixture())))

    def test_saved_decoded_raw_collection_reopens_and_plain_xml_remains_text(self):
        self.execute(r'''
const original=apiHandler,id='e'.repeat(32);let saved;apiHandler=async(path,body)=>{if(path==='/api/plots'&&body){saved={id,name:'Raw histogram',created_at:a.fetched_at,spec:body.spec};return saved;}if(path==='/api/plots')return saved?[saved]:[];if(path==='/api/plots/'+id)return saved;const result=await original(path,body);if(path.endsWith('/raw'))result.raw=JSON.stringify(result.raw);return result;};const view=mount();await settle();await view.q('#ex-raw').fire('click');view.q('#ex-collection').value='1';await view.q('#ex-collection').fire('change');view.q('#ex-type').value='histogram';await view.q('#ex-type').fire('change');await mapField(view,'y',['metric']);await view.q('#ex-render').fire('click');await view.q('#ex-save').fire('click');assert.equal(saved.spec.raw_hash,a.raw_hash);await ex.open(b.id);view.q('#ex-saved').value=id;await view.q('#ex-saved').fire('change');assert.equal(view.spec.collection,'raw');assert.deepEqual([...view.spec.collection_path],['nested','rows']);assert.deepEqual([...view.result.data[0].x],[9,11]);assert.equal(typeof view.retainedRaw,'string');
const xml='<?xml version="1.0"?><feed><entry>example</entry></feed>';apiHandler=async(path,body)=>path.endsWith('/raw')?{dataset:b,raw:xml}:original(path,body);await ex.open(b.id);await view.q('#ex-raw').fire('click');assert.equal(view.raw,xml);assert.equal(view.retainedRaw,xml);assert.equal(view.collections.length,1);assert.match(view.q('#ex-status').textContent,/Retained raw text/);assert.equal(view.snapshot.dataset.raw_hash,b.raw_hash);
''')


if __name__ == '__main__':
    unittest.main()
