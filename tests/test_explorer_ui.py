"""Exercise shipped explorer transforms and real local decoders without a browser.

These tests do not establish WebGL rendering, native file dialogs, layout or
download behavior in WebView2. Those require an actual browser pass.
"""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')
HARNESS = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const context={window:{},console,Blob,Uint8Array,Uint8ClampedArray,DataView,ArrayBuffer,TextEncoder,structuredClone,URL,atob,btoa,setTimeout,clearTimeout};
vm.createContext(context);vm.runInContext(fs.readFileSync('web/explorer.js','utf8'),context);
const qa=context.window.QuantLabExplorer.testing;
const spec=(type,mappings={},options={})=>({schema:'quantlab2.plot.v1',dataset_id:'a'.repeat(32),records_hash:'b'.repeat(64),raw_hash:'c'.repeat(64),collection:'records',collection_path:[],type,mappings,options:{limit:5000,aggregation:'none',...options}});
const clean=x=>JSON.parse(JSON.stringify(x));
(async()=>{const value=await eval('(async()=>{'+input.work+'})()');process.stdout.write(JSON.stringify(value??{ok:true}));})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
'''


def rgb_tiff_fixture():
    """Two unsigned RGB16 pixels without georeferencing, in one strip."""
    tags = [(256, 3, 1, 2), (257, 3, 1, 1), (258, 3, 3, 0), (259, 3, 1, 1),
            (262, 3, 1, 2), (273, 4, 1, 0), (277, 3, 1, 3), (278, 4, 1, 1),
            (279, 4, 1, 12), (284, 3, 1, 1), (339, 3, 3, 0)]
    start = 8 + 2 + len(tags) * 12 + 4
    offsets = {258: start, 339: start + 6, 273: start + 12}
    data = bytearray(b'II*\0' + struct.pack('<I', 8) + struct.pack('<H', len(tags)))
    for tag, typ, count, value in tags:
        data.extend(struct.pack('<HHII', tag, typ, count, offsets.get(tag, value)))
    data.extend(struct.pack('<I', 0) + struct.pack('<3H', 16, 16, 16) + struct.pack('<3H', 1, 1, 1))
    data.extend(struct.pack('<6H', 0, 32768, 65535, 65535, 10000, 0))
    return bytes(data)


@unittest.skipUnless(NODE, 'Node.js required')
class ExplorerTests(unittest.TestCase):
    def execute(self, work):
        result = subprocess.run([NODE, '-e', HARNESS], input=json.dumps({'work': work}), cwd=ROOT,
                                text=True, capture_output=True, encoding='utf-8', timeout=35)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_nested_paths_do_not_traverse_inherited_or_prototype_keys(self):
        self.execute(r'''
const row=JSON.parse('{"a/b":{"~x":3},"__proto__":{"bad":1},"constructor":4}');
assert.equal(qa.readPath(row,['a/b','~x']),3);assert.equal(qa.readPath(row,['constructor']),undefined);assert.equal(qa.readPath({},['toString']),undefined);
const raw={result:{records:[{nested:{price:4,date:'2026-01-01'}},{nested:{price:'5',date:'2026-01-02'}}]}};
assert.deepEqual(clean(qa.discoverCollections(raw)).map(x=>x.path),[['result','records']]);const fields=qa.discoverFields(raw.result.records);assert.equal(fields.find(x=>x.path.at(-1)==='price').type,'number');assert.equal(fields.find(x=>x.path.at(-1)==='date').type,'time');assert.equal(qa.numeric(''),null);assert.equal(qa.numeric('  '),null);assert.equal(qa.numeric('1,000'),null);assert.equal(qa.numeric('false'),null);assert.equal(qa.numeric('-1.2e3'),-1200);
''')

    def test_raw_json_text_decode_is_bounded_and_preserves_plain_text(self):
        self.execute(r'''
const raw={nested:{rows:[{v:2}]}},encoded=JSON.stringify(raw);assert.deepEqual(clean(qa.normalizeRetainedRaw(raw)),raw);assert.deepEqual(clean(qa.normalizeRetainedRaw(encoded)),raw);assert.deepEqual(clean(qa.normalizeRetainedRaw(JSON.stringify(encoded))),raw);assert.equal(typeof qa.normalizeRetainedRaw(JSON.stringify(JSON.stringify(encoded))),'string');const xml='<?xml version="1.0"?><rows><row>2</row></rows>';assert.equal(qa.normalizeRetainedRaw(xml),xml);assert.equal(qa.normalizeRetainedRaw('{malformed'),'{malformed');assert.throws(()=>qa.normalizeRetainedRaw('x'.repeat(24*1024*1024+1)),/24 MiB/);
''')

    def test_uniform_sampling_includes_both_endpoints_and_original_row_ids(self):
        self.execute(r'''
const rows=Array.from({length:10001},(_,i)=>({x:i,y:i*2})),sample=qa.sampleRows(rows,100);assert.equal(sample.length,100);assert.equal(sample[0].index,0);assert.equal(sample.at(-1).index,10000);assert.equal(new Set(sample.map(x=>x.index)).size,100);
const result=qa.buildPlot(rows,spec('scatter',{x:['x'],y:['y']},{limit:100}));assert.equal(result.quality.total,10001);assert.equal(result.quality.examined,100);assert.equal(result.quality.sampled_out,9901);assert.equal(result.quality.plotted,100);
''')

    def test_missing_series_values_leave_visible_gaps_and_exclusion_counts(self):
        self.execute(r'''
const result=qa.buildPlot([{t:'2026-01-01',v:2},{t:'2026-01-02',v:null},{t:'2026-01-03',v:4}],spec('line',{x:['t'],y:['v']}));assert.deepEqual(clean(result.data[0].y),[2,null,4]);assert.equal(result.data[0].connectgaps,false);assert.equal(result.quality.excluded,1);assert.equal(result.rows.length,2);assert.equal(result.quality.plotted,2);
''')

    def test_ohlc_validation_and_volume_trace_preserve_prices(self):
        self.execute(r'''
const rows=[{date:'2026-01-01',o:10,h:12,l:9,c:11,v:500},{date:'2026-01-02',o:10,h:8,l:9,c:11,v:200},{date:'2026-01-03',o:-1,h:2,l:-2,c:1,v:100}];
const mappings={x:['date'],open:['o'],high:['h'],low:['l'],close:['c'],volume:['v']};const result=qa.buildPlot(rows,spec('candlestick',mappings));const trace=result.data.find(x=>x.type==='candlestick');assert.deepEqual(clean(trace.open),[10,-1]);assert.deepEqual(clean(trace.close),[11,1]);assert.equal(result.data.find(x=>x.type==='bar').y[0],500);assert.equal(result.quality.excluded,1);assert.equal(result.layout.xaxis.type,'date');const log=qa.buildPlot(rows,spec('candlestick',mappings,{y_scale:'log'}));assert.equal(log.quality.plotted,1);assert.equal(log.quality.excluded,2);
''')

    def test_coordinate_and_geojson_validation_rejects_bad_geography(self):
        self.execute(r'''
assert.equal(qa.geometryOK({type:'Point',coordinates:[-79.4,43.7]}),true);assert.equal(qa.geometryOK({type:'Point',coordinates:[1000,20]}),false);assert.equal(qa.geometryOK({type:'Point',coordinates:['-79',43]}),false);assert.equal(qa.geometryOK({type:'FeatureCollection',features:[]}),false);
assert.equal(qa.geometryOK({type:'LineString',coordinates:[[0,0]]}),false);assert.equal(qa.geometryOK({type:'Polygon',coordinates:[[[0,0],[1,0],[0,1]]]}),false);assert.equal(qa.geometryOK({type:'Polygon',coordinates:[[[0,0],[1,0],[0,1],[0,0]]]}),true);
const result=qa.buildPlot([{lon:-79.4,lat:43.7},{lon:4,lat:91},{lon:null,lat:2}],spec('globe',{lon:['lon'],lat:['lat']}));assert.equal(result.geojson.features.length,1);assert.equal(result.quality.excluded,2);assert.deepEqual(clean(result.geojson.features[0].geometry.coordinates),[-79.4,43.7]);
''')

    def test_heatmap_duplicate_cells_require_explicit_aggregation(self):
        self.execute(r'''
const rows=[{x:'A',y:'one',z:2},{x:'A',y:'one',z:4},{x:'B',y:'two',z:8}],m={x:['x'],y:['y'],z:['z']};assert.throws(()=>qa.buildPlot(rows,spec('heatmap',m)),/Duplicate grid/);
const result=qa.buildPlot(rows,spec('heatmap',m,{aggregation:'mean'}));assert.equal(result.data[0].z[0][0],3);assert.equal(result.data[0].z[0][1],null);assert.equal(result.data[0].connectgaps,false);
assert.equal(result.layout.xaxis.type,'category');assert.equal(result.layout.yaxis.type,'category');
''')

    def test_pearson_correlation_handles_constant_fields_and_incomplete_rows(self):
        self.execute(r'''
const result=qa.buildPlot([{a:1,b:2,c:3},{a:2,b:4,c:3},{a:3,b:6,c:3},{a:null,b:7,c:3}],spec('correlation',{x:['a'],y:['b'],z:['c']}));assert.equal(result.quality.plotted,3);assert.equal(result.quality.excluded,1);assert.ok(Math.abs(result.data[0].z[0][1]-1)<1e-12);assert.equal(result.data[0].z[2][2],null);
assert.equal(result.layout.xaxis.type,'category');assert.equal(result.layout.yaxis.type,'category');
''')

    def test_log_exclusions_and_bubble_sizes_are_not_silently_repaired(self):
        self.execute(r'''
const result=qa.buildPlot([{x:1,y:2,s:4},{x:0,y:4,s:2},{x:2,y:8,s:-3}],spec('bubble',{x:['x'],y:['y'],size:['s']},{x_scale:'log'}));assert.equal(result.quality.plotted,1);assert.equal(result.quality.excluded,2);assert.equal(result.rows[0].x,1);
''')

    def test_supported_trace_registry_builds_real_trace_types(self):
        self.execute(r'''
const rows=[{x:1,y:2,z:3,label:'A',parent:'',target:'B',v:2,a:1,b:2,c:3},{x:2,y:4,z:6,label:'B',parent:'',target:'C',v:3,a:2,b:3,c:4},{x:3,y:3,z:5,label:'C',parent:'',target:'A',v:4,a:3,b:4,c:5}];
const fields={x:['x'],y:['y'],z:['z'],label:['label'],parent:['parent'],target:['target'],value:['v'],a:['a'],b:['b'],c:['c']};
for(const type of ['area','bar','scatter','scatter3d','mesh3d','histogram','histogram2d','box','violin','contour','surface','pie','donut','treemap','sunburst','waterfall','polar','ternary','sankey']){const m={};for(const key of qa.TYPES[type].fields)if(fields[key])m[key]=fields[key];const result=qa.buildPlot(rows,spec(type,m));assert.ok(result.data.length>0,type);assert.equal(result.quality.plotted,3,type);assert.ok(result.data.every(t=>t.type),type);}
assert.equal(Object.keys(qa.TYPES).length,32);
''')

    def test_csv_exact_quoting_and_optional_formula_protection(self):
        self.execute(r'''
const rows=[{s:'=WEBSERVICE("https://invalid")',n:-2},{s:'café,\n"quoted"',n:0},{s:' @SUM(1)',n:4}],cols=[{path:['s'],label:'Text'},{path:['n'],label:'Number'}];const output=qa.csv(rows,cols);assert.match(output,/'=WEBSERVICE/);assert.match(output,/"-2"/);assert.match(output,/café,\n""quoted""/);assert.match(output,/' @SUM/);assert.ok(!qa.csv(rows,cols,{spreadsheetSafe:false}).includes("'=WEBSERVICE"));
''')

    def test_plain_spec_rejects_urls_code_unknown_options_and_unsafe_paths(self):
        self.execute(r'''
assert.throws(()=>qa.validateSpec({...spec('line'),url:'https://invalid'}),/Unknown/);assert.throws(()=>qa.validateSpec(spec('line',{x:['__proto__']})),/mapping/);assert.throws(()=>qa.validateSpec(spec('line',{}, {script:'alert(1)'})),/Unknown/);assert.throws(()=>qa.validateSpec(spec('map',{}, {projection:'https://invalid/style.json'})),/projection/);assert.throws(()=>qa.validateSpec(spec('line',{}, {limit:500000})),/limit/);assert.throws(()=>qa.validateSpec(spec('line',{}, {raster_min:2,raster_max:1})),/minimum/);
''')

    def test_tracks_keep_interleaved_groups_and_break_only_invalid_group_rows(self):
        self.execute(r'''
const rows=[{g:'A',lon:1,lat:1},{g:'B',lon:2,lat:2},{g:'C',lon:3,lat:3},{g:'A',lon:4,lat:4},{g:'B',lon:5,lat:5},{g:'C',lon:6,lat:6}],s=spec('tracks',{group:['g'],lon:['lon'],lat:['lat']});let result=qa.buildPlot(rows,s),tracks=qa.trackFeatures(result,s);assert.equal(tracks.length,3);assert.deepEqual(clean(tracks[0].geometry.coordinates),[[1,1],[4,4]]);
rows.splice(3,0,{g:'A',lon:null,lat:4});result=qa.buildPlot(rows,s);tracks=qa.trackFeatures(result,s);assert.equal(tracks.length,2);assert.ok(tracks.every(t=>t.properties.label!=='A'));
''')

    def test_country_sentinels_are_excluded_and_dates_require_real_calendar_and_zone(self):
        self.execute(r'''
const result=qa.buildPlot([{country:'-99',v:3},{country:'CAN',v:4}],spec('choropleth',{location:['country'],value:['v']}));assert.equal(result.quality.plotted,1);assert.equal(result.quality.excluded,1);assert.equal(result.rows[0].country,'CAN');assert.equal(qa.dateValue('2026-02-30'),null);assert.equal(qa.dateValue('2026-01-01T12:00:00'),null);assert.ok(qa.dateValue('2026-01-01T12:00:00-05:00')!==null);
''')

    def test_rgb16_scaling_is_full_range_and_unsupported_formats_fail_explicitly(self):
        self.execute(r'''
const pixels=qa.rgbPixels(new Uint16Array([0,32768,65535,65535,10000,0]),2,1,{photometric:2,bits:[16,16,16],sampleFormat:[1,1,1]});assert.deepEqual([...pixels],[0,128,255,255,255,39,0,255]);assert.throws(()=>qa.rgbPixels([new Uint16Array([1,2]),new Uint16Array([1,2]),new Uint16Array([1,2])],2,1),/packed/);assert.throws(()=>qa.rgbPixels(new Float32Array([0,.5,1]),1,1,{photometric:2,bits:[32,32,32],sampleFormat:[3,3,3]}),/unsigned/);
''')

    def test_actual_rgb16_decoder_is_packed_and_native_tiff_can_lack_geokeys(self):
        self.execute("""
const GeoTIFF=require('./web/vendor/geotiff/3.0.5/geotiff.js'),bytes=Uint8Array.from(%s),file=await GeoTIFF.fromArrayBuffer(bytes.buffer),image=await file.getImage();assert.equal(image.getGeoKeys(),null);const rgb=await image.readRGB({width:2,height:1,enableAlpha:true,interleave:true,resampleMethod:'nearest'});assert.equal(rgb.length,6);const rgba=qa.rgbPixels(rgb,2,1,{photometric:image.fileDirectory.getValue('PhotometricInterpretation'),bits:[...image.fileDirectory.getValue('BitsPerSample')],sampleFormat:[...image.fileDirectory.getValue('SampleFormat')]});assert.deepEqual([...rgba],[0,128,255,255,255,39,0,255]);
""" % json.dumps(list(rgb_tiff_fixture())))

    def test_html_is_escaped_in_plot_labels_and_hover_data(self):
        self.execute(r'''
const result=qa.buildPlot([{x:1,y:3,symbol:'<img src=x onerror=alert(1)>'}],spec('scatter',{x:['x'],y:['y']},{title:'<script>bad</script>'}));assert.ok(!result.layout.title.text.includes('<script>'));assert.ok(!result.data[0].customdata[0].includes('<img'));assert.match(result.data[0].customdata[0],/&lt;img/);
const category=qa.buildPlot([{x:'<a href="https://invalid">link</a>',y:3}],spec('bar',{x:['x'],y:['y']}));assert.ok(!category.data[0].x[0].includes('<a'));assert.match(category.data[0].x[0],/&lt;a/);
''')

    def test_image_headers_and_decode_bounds_and_retained_bytes(self):
        self.execute(r'''
const bytes=new Uint8Array(24);bytes.set([137,80,78,71]);new DataView(bytes.buffer).setUint32(16,100);new DataView(bytes.buffer).setUint32(20,50);assert.deepEqual(clean(qa.imageDimensions(bytes)),{width:100,height:50,mime:'image/png'});assert.throws(()=>qa.boundedDimensions(50000,10),/bounds/);assert.throws(()=>qa.boundedDimensions(10000,10000),/bounds/);assert.deepEqual([...qa.assetBytes({image_base64:'AQIDBA=='})],[1,2,3,4]);assert.throws(()=>qa.assetBytes({image_base64:'javascript:bad'}),/retained/);
''')

    def test_real_local_proj4_transforms_supported_utm_and_rejects_unknown_crs(self):
        self.execute(r'''
const proj=require('./web/vendor/proj4/2.23.0/proj4.js');const p=qa.projectCoordinates([500000,4649776.22482],32632,proj);assert.ok(Math.abs(p[0]-9)<1e-6);assert.ok(Math.abs(p[1]-42)<1e-6);const merc=qa.projectCoordinates([0,0],3857,proj);assert.ok(Math.abs(merc[0])<1e-8&&Math.abs(merc[1])<1e-8);assert.throws(()=>qa.projectCoordinates([1,2],99999,proj),/CRS/);
''')

    def test_svg_data_url_decode_preserves_exact_bytes(self):
        self.execute(r'''
const xml='<svg xmlns="http://www.w3.org/2000/svg"><text>café &amp; Δ</text></svg>';assert.equal(await qa.blobFromURL('data:image/svg+xml,'+encodeURIComponent(xml)).text(),xml);assert.equal(await qa.blobFromURL('data:image/svg+xml;base64,'+Buffer.from(xml).toString('base64')).text(),xml);assert.throws(()=>qa.blobFromURL('https://invalid/image.svg'),/invalid/);
''')

    def test_real_geotiff_v3_reads_scalar_pixels_and_georeferencing(self):
        # A tiny uncompressed TIFF with GeoKeys, tiepoint and scale avoids
        # testing a mock API against another mock API.
        tags = [(256, 3, 1, 2), (257, 3, 1, 2), (258, 3, 1, 16), (259, 3, 1, 1),
                (262, 3, 1, 1), (273, 4, 1, 0), (277, 3, 1, 1), (278, 4, 1, 2), (279, 4, 1, 8),
                (339, 3, 1, 1), (33550, 12, 3, 0), (33922, 12, 6, 0), (34735, 3, 12, 0)]
        start = 8 + 2 + len(tags) * 12 + 4
        scale = struct.pack('<3d', 1, 1, 0)
        tie = struct.pack('<6d', 1, 1, 0, -80, 45, 0)
        keys = struct.pack('<12H', 1, 1, 0, 2, 1024, 0, 1, 2, 2048, 0, 1, 4326)
        offsets = {33550: start, 33922: start + len(scale), 34735: start + len(scale) + len(tie), 273: start + len(scale) + len(tie) + len(keys)}
        data = bytearray(b'II*\0' + struct.pack('<I', 8) + struct.pack('<H', len(tags)))
        for tag, typ, count, value in tags:
            data.extend(struct.pack('<HHII', tag, typ, count, offsets.get(tag, value)))
        data.extend(struct.pack('<I', 0) + scale + tie + keys + struct.pack('<4H', 10, 20, 30, 40))
        self.execute("""
const GeoTIFF=require('./web/vendor/geotiff/3.0.5/geotiff.js');const bytes=Uint8Array.from(%s);const file=await GeoTIFF.fromArrayBuffer(bytes.buffer),image=await file.getImage();assert.equal(image.getWidth(),2);assert.equal(image.getHeight(),2);assert.equal(image.getGeoKeys().GeographicTypeGeoKey,4326);assert.deepEqual([...image.getOrigin()],[-80,45,0]);assert.deepEqual([...image.fileDirectory.getValue('ModelPixelScale')],[1,1,0]);assert.deepEqual([...qa.rasterTransform(image)],[-81,1,0,46,0,-1]);const pixels=await image.readRasters({samples:[0],width:2,height:2,resampleMethod:'nearest'});assert.deepEqual([...pixels[0]],[10,20,30,40]);
""" % json.dumps(list(data)))


class VendorAssetsTests(unittest.TestCase):
    def test_every_pinned_file_matches_manifest_and_country_basemap_is_local(self):
        folder = ROOT / 'web/vendor'
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        for asset in manifest['assets']:
            data = (folder / asset['path']).read_bytes()
            self.assertEqual(len(data), asset['bytes'])
            self.assertEqual(hashlib.sha256(data).hexdigest(), asset['sha256'])
        countries = json.loads((folder / 'natural-earth/5.1.1/countries.geojson').read_text(encoding='utf-8'))
        self.assertEqual(len(countries['features']), 177)
        self.assertTrue(any(row['properties']['ADM0_A3'] == 'CAN' for row in countries['features']))
        self.assertTrue(all(row['geometry']['type'] == 'MultiPolygon' for row in countries['features']))


if __name__ == '__main__':
    unittest.main()
