'use strict';
(() => {
  const VERSIONS={plotly:'4.3.1',maplibre:'5.24.1',geotiff:'3.0.5',proj4:'2.23.0',basemap:'5.1.1'};
  const LIMIT=20000, FIELD_LIMIT=240, UNSAFE=new Set(['__proto__','prototype','constructor']);
  const own=(value,key)=>value!==null&&typeof value==='object'&&Object.hasOwn(value,key);
  const text=value=>value===null||value===undefined?'':typeof value==='object'?JSON.stringify(value):String(value);
  const html=value=>text(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function chartLegend(value){
    let label=text(value).replace(/\s+/g,' ').trim();
    const token=/^(?:TA-?Lib|C\+\+\s*20|Eigen|Boost(?:\.Math)?|LightGBM|OpenCV|ONNX(?:\s+Runtime)?|HiGHS)\b[\s,·&/+-]*/i;
    for(let i=0;i<8&&token.test(label);i++)label=label.replace(token,'').trim();
    return label||text(value).trim();
  }
  const pathName=path=>path.length?'/'+path.map(v=>String(v).replace(/~/g,'~0').replace(/\//g,'~1')).join('/'):'(value)';
  const samePath=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const pathOK=path=>Array.isArray(path)&&path.length<=24&&path.every(key=>(typeof key==='string'&&key.length>0&&key.length<=256&&!/[\x00-\x1f]/.test(key)&&!UNSAFE.has(key))||(Number.isInteger(key)&&key>=0&&key<=200000));
  function readPath(row,path){if(!pathOK(path))return undefined;for(const key of path){if(!own(row,key))return undefined;row=row[key];}return row;}
  function numeric(value){return typeof value==='number'?Number.isFinite(value)?value:null:typeof value==='string'&&/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())&&value.trim()!==''&&Number.isFinite(Number(value))?Number(value):null;}
  function normalizeRetainedRaw(value){
    let decoded=value;
    for(let layer=0;layer<2&&typeof decoded==='string';layer++){
      if(new TextEncoder().encode(decoded).byteLength>24*1024*1024)throw Error('Retained raw text exceeds the 24 MiB explorer decode limit.');
      if(!/^[\s]*[\[{"]/.test(decoded))break;
      try{decoded=JSON.parse(decoded);}catch{break;}
    }
    return decoded;
  }
  function dateValue(value){if(typeof value!=='string'||!/^\d{4}-\d\d-\d\d(?:$|T\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)$)/.test(value))return null;const day=Date.parse(value.slice(0,10)+'T00:00:00Z');if(!Number.isFinite(day)||new Date(day).toISOString().slice(0,10)!==value.slice(0,10))return null;const n=Date.parse(value);return Number.isFinite(n)?n:null;}
  function discoverCollections(raw){
    const found=[],seen=new WeakSet();
    function visit(value,path,depth){
      if(!value||typeof value!=='object'||seen.has(value)||depth>7||found.length>=80)return;
      seen.add(value);
      if(Array.isArray(value)){
        if(value.length&&value.slice(0,20).every(row=>row!==null&&typeof row==='object'&&!Array.isArray(row)))found.push({path,count:value.length,label:pathName(path)});
        // A nested per-row collection is selected from its explicit parent index.
        value.slice(0,3).forEach((row,index)=>visit(row,[...path,index],depth+1));
      }else for(const key of Object.keys(value).slice(0,100))if(!UNSAFE.has(key))visit(value[key],[...path,key],depth+1);
    }
    visit(raw,[],0);return found;
  }
  function discoverFields(rows){
    const fields=new Map();
    function visit(value,path,depth){
      if(depth>6||fields.size>=FIELD_LIMIT)return;
      if(value&&typeof value==='object'&&!Array.isArray(value)){
        if(value.type&&Array.isArray(value.coordinates))add(path,'geometry',value);
        else for(const key of Object.keys(value).slice(0,80))if(!UNSAFE.has(key))visit(value[key],[...path,key],depth+1);
      }else if(!Array.isArray(value))add(path,value===null?'missing':numeric(value)!==null?'number':dateValue(value)!==null?'time':typeof value==='boolean'?'boolean':'text',value);
    }
    function add(path,kind,value){const key=JSON.stringify(path);if(!fields.has(key))fields.set(key,{path,label:pathName(path),counts:{},sample:value});const f=fields.get(key);f.counts[kind]=(f.counts[kind]||0)+1;}
    rows.slice(0,1000).forEach(row=>visit(row,[],0));
    return [...fields.values()].map(field=>({...field,type:Object.entries(field.counts).filter(([k])=>k!=='missing').sort((a,b)=>b[1]-a[1])[0]?.[0]||'missing'}));
  }
  function sampleRows(rows,limit=5000){
    limit=Math.max(1,Math.min(LIMIT,Math.trunc(limit)||5000));
    if(rows.length<=limit)return rows.map((row,index)=>({row,index}));
    if(limit===1)return [{row:rows[0],index:0}];
    return Array.from({length:limit},(_,i)=>{const index=Math.floor(i*(rows.length-1)/(limit-1));return {row:rows[index],index};});
  }
  const TYPES={
    table:{name:'Table',fields:[]},line:{name:'Line',fields:['x','y','group']},area:{name:'Area',fields:['x','y','group']},bar:{name:'Bar',fields:['x','y','group']},
    candlestick:{name:'Candlestick + volume',fields:['x','open','high','low','close','volume','group']},ohlc:{name:'OHLC',fields:['x','open','high','low','close','group']},
    scatter:{name:'Scatter',fields:['x','y','color','group']},bubble:{name:'Bubble',fields:['x','y','size','group']},scatter3d:{name:'3D scatter',fields:['x','y','z','group']},mesh3d:{name:'3D triangulated mesh',fields:['x','y','z']},
    histogram:{name:'Histogram',fields:['y','group']},histogram2d:{name:'2D histogram',fields:['x','y']},box:{name:'Box',fields:['y','group']},violin:{name:'Violin',fields:['y','group']},
    heatmap:{name:'Heatmap',fields:['x','y','z']},correlation:{name:'Correlation matrix',fields:['x','y','z','value']},contour:{name:'Contour',fields:['x','y','z']},surface:{name:'3D surface',fields:['x','y','z']},
    pie:{name:'Pie',fields:['label','value']},donut:{name:'Donut',fields:['label','value']},treemap:{name:'Treemap',fields:['label','parent','value']},sunburst:{name:'Sunburst',fields:['label','parent','value']},waterfall:{name:'Waterfall',fields:['x','y']},
    polar:{name:'Polar',fields:['x','y','group']},ternary:{name:'Ternary',fields:['a','b','c','group']},sankey:{name:'Sankey',fields:['label','target','value']},
    map:{name:'Map · 2D',fields:['lon','lat','geometry','value','label','group']},globe:{name:'Globe · 3D',fields:['lon','lat','geometry','value','label','group']},tracks:{name:'Geographic tracks',fields:['lon','lat','x','group']},choropleth:{name:'Country choropleth',fields:['location','value']},
    image:{name:'Image asset',fields:[]},raster:{name:'GeoTIFF raster / pixels',fields:[]}
  };
  const MAP_TYPES=new Set(['map','globe','tracks','choropleth']);
  const initialMapZoom=(spec,ordinaryMaximum)=>spec.type==='globe'||spec.options.projection==='globe'?1.25:ordinaryMaximum;
  const FIELD_NAMES={x:'X / time / category',y:'Y / numeric value',z:'Z / cell value',color:'Color (numeric)',size:'Bubble area (nonnegative)',group:'Series / group',open:'Open',high:'High',low:'Low',close:'Close',volume:'Volume (optional)',lat:'Latitude',lon:'Longitude',geometry:'GeoJSON geometry (optional)',label:'Label / source node',value:'Value',parent:'Parent ID (optional)',target:'Target node',a:'A',b:'B',c:'C',location:'Country ISO-3 / ADM0 code'};
  const plotValue=value=>typeof value==='string'&&numeric(value)===null&&dateValue(value)===null?html(value):value;
  function compatibility(type,fields,hasAsset=false){
    const numbers=fields.filter(f=>f.type==='number').length;
    if(['image','raster'].includes(type))return hasAsset?'':'needs a retained image asset';
    if(type==='table')return '';
    if(['map','globe','tracks'].includes(type))return fields.some(f=>f.type==='geometry')||numbers>=2?'':'needs geometry or longitude / latitude';
    const required=['candlestick','ohlc'].includes(type)?4:['scatter3d','mesh3d','surface','contour','bubble','ternary'].includes(type)?3:['scatter','histogram2d','correlation'].includes(type)?2:1;
    return numbers>=required?'':'needs '+required+' numeric field'+(required>1?'s':'');
  }
  function validateSpec(spec){
    if(!spec||typeof spec!=='object'||Array.isArray(spec)||spec.schema!=='quantlab2.plot.v1')throw Error('Choose a QuantLab2 plot specification.');
    const allowed=new Set(['schema','dataset_id','records_hash','raw_hash','collection','collection_path','type','mappings','options','renderer_versions']);
    if(Object.keys(spec).some(key=>!allowed.has(key)))throw Error('Unknown plot specification field.');
    if(!own(TYPES,spec.type)||!['records','raw'].includes(spec.collection)||!pathOK(spec.collection_path))throw Error('Invalid chart type or record collection.');
    if(typeof spec.dataset_id!=='string'||!/^[a-f0-9]{32}$/.test(spec.dataset_id)||!/^[a-f0-9]{64}$/.test(spec.records_hash||''))throw Error('The plot needs an exact saved dataset and records hash.');
    if(spec.raw_hash!==undefined&&!/^[a-f0-9]{64}$/.test(spec.raw_hash))throw Error('Invalid raw-data hash.');
    if(!spec.mappings||typeof spec.mappings!=='object'||Array.isArray(spec.mappings)||Object.keys(spec.mappings).some(key=>!own(FIELD_NAMES,key)||!pathOK(spec.mappings[key])))throw Error('Invalid field mapping.');
    const o=spec.options||{},keys=['title','limit','sort_x','aggregation','projection','band','palette','raster_min','raster_max','raster_rgb','raster_map','x_scale','y_scale','bins'];
    if(typeof o!=='object'||Array.isArray(o)||Object.keys(o).some(key=>!keys.includes(key)))throw Error('Unknown chart option.');
    if(o.title!==undefined&&(typeof o.title!=='string'||o.title.length>180))throw Error('Title is limited to 180 characters.');
    if(o.limit!==undefined&&(!Number.isInteger(o.limit)||o.limit<100||o.limit>LIMIT))throw Error('Plot limit must be 100–20,000 rows.');
    if(o.aggregation!==undefined&&!['none','sum','mean','count'].includes(o.aggregation))throw Error('Invalid aggregation.');
    if(o.projection!==undefined&&!['mercator','globe'].includes(o.projection))throw Error('Invalid projection.');
    for(const key of ['sort_x','raster_rgb','raster_map'])if(o[key]!==undefined&&typeof o[key]!=='boolean')throw Error('Invalid '+key+' option.');
    for(const key of ['x_scale','y_scale'])if(o[key]!==undefined&&!['linear','log'].includes(o[key]))throw Error('Invalid axis scale.');
    if(o.band!==undefined&&(!Number.isInteger(o.band)||o.band<0||o.band>15))throw Error('Band must be 0–15.');
    if(o.bins!==undefined&&(!Number.isInteger(o.bins)||o.bins<2||o.bins>200))throw Error('Histogram bin target must be 2–200.');
    if(o.palette!==undefined&&!['orange','viridis'].includes(o.palette))throw Error('Invalid palette.');
    for(const key of ['raster_min','raster_max'])if(o[key]!==undefined&&o[key]!==null&&(typeof o[key]!=='number'||!Number.isFinite(o[key])))throw Error('Invalid raster range.');
    if(o.raster_min!==undefined&&o.raster_min!==null&&o.raster_max!==undefined&&o.raster_max!==null&&o.raster_min>=o.raster_max)throw Error('Raster minimum must be below maximum.');
    return spec;
  }
  function geometryOK(geometry){
    if(!geometry)return false;
    let count=0;
    const point=coords=>{count++;return count<=50000&&Array.isArray(coords)&&coords.length>=2&&coords.length<=3&&coords.every(v=>typeof v==='number'&&Number.isFinite(v))&&Math.abs(coords[0])<=180&&Math.abs(coords[1])<=90;};
    const line=coords=>Array.isArray(coords)&&coords.length>=2&&coords.every(point);
    const ring=coords=>Array.isArray(coords)&&coords.length>=4&&coords.every(point)&&coords[0].length===coords.at(-1).length&&coords[0].every((v,i)=>v===coords.at(-1)[i]);
    const polygon=coords=>Array.isArray(coords)&&coords.length>=1&&coords.every(ring);
    const multi=(coords,test)=>Array.isArray(coords)&&coords.length>=1&&coords.every(test);
    const tests={Point:point,MultiPoint:coords=>multi(coords,point),LineString:line,MultiLineString:coords=>multi(coords,line),Polygon:polygon,MultiPolygon:coords=>multi(coords,polygon)};
    return own(tests,geometry.type)&&tests[geometry.type](geometry.coordinates);
  }
  function csv(rows,columns,{spreadsheetSafe=true}={}){
    const cell=value=>{let s=text(value);if(spreadsheetSafe&&typeof value!=='number'&&/^[\s]*[=+@-]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';};
    return [columns.map(column=>cell(column.label||pathName(column.path))).join(','),...rows.map(row=>columns.map(column=>cell(readPath(row,column.path))).join(','))].join('\r\n')+'\r\n';
  }
  function buildPlot(rows,spec,metadata={}){
    validateSpec(spec);if(!Array.isArray(rows))throw Error('Selected collection is not a row array.');
    const type=spec.type,m=spec.mappings,o=spec.options||{},sample=sampleRows(rows,o.limit||5000),quality={total:rows.length,examined:sample.length,sampled_out:rows.length-sample.length,plotted:0,excluded:0,reasons:{},notes:[]};
    const accepted=[],rejected=[],missing=(entry,reason,values)=>{quality.excluded++;quality.reasons[reason]=(quality.reasons[reason]||0)+1;rejected.push({...entry,values,reason});return null;};
    const get=(row,key)=>m[key]===undefined?undefined:readPath(row,m[key]);
    const number=(row,key)=>numeric(get(row,key));
    const has=key=>m[key]!==undefined;
    const need=keys=>{const missing=keys.filter(key=>!has(key));if(missing.length)throw Error('Select '+missing.map(key=>FIELD_NAMES[key]||key).join(', ')+'.');};
    if(type==='table'){accepted.push(...sample);quality.plotted=accepted.length;return {data:[],layout:{},quality,entries:accepted,rows:accepted.map(e=>e.row)};}
    if(['image','raster'].includes(type))return {data:[],layout:{},quality,entries:[],rows:[]};
    let required=TYPES[type].fields.filter(key=>!['group','color','volume','parent'].includes(key));
    if(MAP_TYPES.has(type))required=type==='choropleth'?['location','value']:has('geometry')?['geometry']:['lon','lat'];
    if(type==='correlation'){if(TYPES[type].fields.filter(has).length<2)throw Error('Select at least two numeric fields.');required=[];}
    need(required);
    const numericKeys=new Set(['y','z','size','open','high','low','close','volume','lat','lon','value','a','b','c','color']);
    if(type==='heatmap')numericKeys.delete('y');
    if(['scatter','bubble','scatter3d','mesh3d','histogram2d','surface','contour'].includes(type))numericKeys.add('x');
    for(const entry of sample){
      const row=entry.row,values={};let reason='';
      for(const key of TYPES[type].fields){if(!has(key))continue;const raw=get(row,key);values[key]=numericKeys.has(key)?numeric(raw):raw;
        if(required.includes(key)&&(values[key]===null||values[key]===undefined||values[key]===''))reason='Missing / invalid '+key;
        if(numericKeys.has(key)&&required.includes(key)&&values[key]===null)reason='Missing / nonnumeric '+key;
      }
      if(type==='correlation')for(const key of TYPES[type].fields.filter(has)){values[key]=number(row,key);if(values[key]===null)reason='Incomplete numeric row';}
      if(MAP_TYPES.has(type)&&type!=='choropleth'){
        if(has('geometry')){if(!geometryOK(values.geometry))reason='Invalid GeoJSON / longitude / latitude';}
        else if(values.lon===null||values.lat===null||Math.abs(values.lon)>180||Math.abs(values.lat)>90)reason='Invalid longitude / latitude';
        if(type==='tracks'&&values.geometry)reason='Tracks need point coordinates';
      }
      if(['candlestick','ohlc'].includes(type)&&![values.open,values.high,values.low,values.close].some(v=>v===null)){
        if(values.high<Math.max(values.open,values.close,values.low)||values.low>Math.min(values.open,values.close,values.high))reason='Invalid OHLC range';
        if(o.y_scale==='log'&&Math.min(values.open,values.high,values.low,values.close)<=0)reason='Nonpositive log OHLC';
      }
      if(['bubble','pie','donut','treemap','sunburst','sankey','ternary'].includes(type)&&['size','value','a','b','c'].some(key=>has(key)&&values[key]<0))reason='Negative size / composition value';
      if(type==='ternary'&&values.a+values.b+values.c<=0)reason='Zero ternary total';
      if(type==='choropleth'&&!/^[A-Z]{3}$/.test(text(values.location).trim().toUpperCase()))reason='Invalid ISO-3 / ADM0 country code';
      const axes=!['correlation','map','globe','tracks','choropleth'].includes(type);
      if(axes&&o.x_scale==='log'&&has('x')&&(numeric(values.x)===null||numeric(values.x)<=0))reason='Nonpositive log X';
      if(axes&&type!=='histogram'&&o.y_scale==='log'&&has('y')&&(numeric(values.y)===null||numeric(values.y)<=0))reason='Nonpositive log Y';
      if(type==='histogram'&&o.x_scale==='log'&&(values.y===null||values.y<=0))reason='Nonpositive log histogram value';
      if(has('x')&&/time|date|timestamp/i.test(String(m.x.at(-1)))&&dateValue(values.x)===null&&numeric(values.x)===null)reason='Invalid timestamp';
      if(reason){missing(entry,reason,values);if(['line','area'].includes(type)&&values.x!==undefined&&values.x!==null)accepted.push({...entry,values:{...values,y:null},gap:true});}
      else accepted.push({...entry,values});
    }
    quality.plotted=accepted.filter(e=>!e.gap).length;
    if(!quality.plotted)throw Object.assign(Error('No compatible observations. '+Object.entries(quality.reasons).map(([k,v])=>k+': '+v).join(' · ')),{quality});
    if(o.sort_x&&has('x'))accepted.sort((a,b)=>{const av=a.values.x,bv=b.values.x;return (numeric(av)??dateValue(av)??text(av))<(numeric(bv)??dateValue(bv)??text(bv))?-1:(numeric(av)??dateValue(av)??text(av))>(numeric(bv)??dateValue(bv)??text(bv))?1:a.index-b.index;});
    const valid=accepted.filter(e=>!e.gap),groups=new Map();
    if(type==='mesh3d'&&valid.length>5000)throw Error('Inferred meshes are limited to 5,000 points; reduce Maximum examined rows.');
    for(const entry of accepted){const key=has('group')?chartLegend(entry.values.group):'Observations';if(!groups.has(key))groups.set(key,[]);groups.get(key).push(entry);}
    if(groups.size>80)throw Error('More than 80 series; choose a field with fewer groups or use a smaller collection.');
    const title=html(chartLegend(o.title||TYPES[type].name)),layout={title:{text:title},xaxis:{title:{text:html(chartLegend(has('x')?pathName(m.x):''))},type:o.x_scale||'linear'},yaxis:{title:{text:html(chartLegend(has('y')?pathName(m.y):''))},type:o.y_scale||'linear'},hovermode:'closest'};
    if(has('x')&&dateValue(valid[0]?.values.x)!==null&&o.x_scale!=='log')layout.xaxis.type='date';
    else if(has('x')&&numeric(valid[0]?.values.x)===null&&o.x_scale!=='log')layout.xaxis.type='category';
    if(type==='heatmap'&&numeric(valid[0]?.values.y)===null&&o.y_scale!=='log')layout.yaxis.type=dateValue(valid[0]?.values.y)!==null?'date':'category';
    if(type==='correlation'){layout.xaxis={type:'category'};layout.yaxis={type:'category'};}
    if(['box','violin'].includes(type))layout.xaxis={type:'category'};
    const clockFields=discoverFields(rows).filter(field=>/^(symbol|source|source_id|event_time|available_at|retrieved_at|fetched_at|units?|currency|instrument_id|observation_date)$/.test(String(field.path.at(-1)))).slice(0,14);
    const custom=entry=>'Row '+entry.index+'<br>Dataset '+html(spec.dataset_id)+(metadata.source_id?'<br>Provider '+html(metadata.source_id):'')+(metadata.fetched_at?'<br>Retrieved '+html(metadata.fetched_at):'')+'<br>'+clockFields.map(field=>html(field.label)+': '+html(text(readPath(entry.row,field.path)).slice(0,240)||'unknown')).join('<br>');
    const colorscale=o.palette==='viridis'?'Viridis':[[0,'#fff4df'],[.45,'#ee702a'],[1,'#6b2400']];
    if(['scatter3d','mesh3d','surface'].includes(type))layout.scene={xaxis:{title:{text:html(chartLegend(pathName(m.x)))},type:o.x_scale||'linear'},yaxis:{title:{text:html(chartLegend(pathName(m.y)))},type:o.y_scale||'linear'},zaxis:{title:{text:html(chartLegend(pathName(m.z)))}}};
    if(type==='histogram'){layout.xaxis={title:{text:html(chartLegend(pathName(m.y)))},type:o.x_scale||'linear'};layout.yaxis.title={text:'Examined observations'};}
    if(type==='polar')layout.polar={radialaxis:{type:o.y_scale||'linear'}};
    let data=[];
    if(MAP_TYPES.has(type)){
      const features=valid.map(entry=>{const v=entry.values;return {type:'Feature',id:entry.index,geometry:v.geometry||{type:'Point',coordinates:[v.lon,v.lat]},properties:{row:entry.index,label:text(v.label??v.location??entry.index).slice(0,200),value:v.value??null,group:text(v.group||''),hover:custom(entry).replace(/<br>/g,'\n')}};});
      return {data:[],layout,geojson:{type:'FeatureCollection',features},quality,entries:valid,rejected,rows:valid.map(e=>e.row)};
    }
    if(['heatmap','contour','surface'].includes(type)){
      const xs=[...new Set(valid.map(e=>e.values.x))],ys=[...new Set(valid.map(e=>e.values.y))];
      if(xs.length*ys.length>250000)throw Error('Grid exceeds 250,000 cells; reduce the collection or choose scatter.');
      if(type!=='heatmap'){xs.sort((a,b)=>a-b);ys.sort((a,b)=>a-b);}
      const cells=new Map();for(const e of valid){const key=JSON.stringify([e.values.x,e.values.y]);if(!cells.has(key))cells.set(key,[]);cells.get(key).push(e.values.z);}
      if(o.aggregation!=='sum'&&o.aggregation!=='mean'&&o.aggregation!=='count'&&[...cells.values()].some(v=>v.length>1))throw Error('Duplicate grid cells need an explicit aggregation (sum, mean or count).');
      const z=ys.map(y=>xs.map(x=>{const v=cells.get(JSON.stringify([x,y]));return !v?null:o.aggregation==='count'?v.length:o.aggregation==='sum'?v.reduce((a,b)=>a+b,0):o.aggregation==='mean'?v.reduce((a,b)=>a+b,0)/v.length:v[0];}));
      data=[{type,x:xs.map(plotValue),y:ys.map(plotValue),z,colorscale,connectgaps:false}];quality.notes.push('Empty grid cells remain missing. '+(o.aggregation||'none')+' aggregation.');
    }else if(type==='correlation'){
      const keys=TYPES[type].fields.filter(has),names=keys.map(k=>html(pathName(m[k])));
      const z=keys.map(a=>keys.map(b=>{const av=valid.map(e=>e.values[a]),bv=valid.map(e=>e.values[b]),am=av.reduce((s,v)=>s+v,0)/av.length,bm=bv.reduce((s,v)=>s+v,0)/bv.length;let ab=0,aa=0,bb=0;for(let i=0;i<av.length;i++){const x=av[i]-am,y=bv[i]-bm;ab+=x*y;aa+=x*x;bb+=y*y;}return aa&&bb&&valid.length>1?ab/Math.sqrt(aa*bb):null;}));
      data=[{type:'heatmap',x:names,y:names,z,zmin:-1,zmax:1,colorscale:'RdBu',reversescale:true}];quality.notes.push('Pearson correlation; complete rows across selected fields. Constant fields have missing correlation.');
    }else if(['pie','donut','treemap','sunburst','sankey'].includes(type)){
      if(type==='sankey'){
        const labels=[...new Set(valid.flatMap(e=>[text(e.values.label),text(e.values.target)]))];
        data=[{type:'sankey',node:{label:labels.map(html)},link:{source:valid.map(e=>labels.indexOf(text(e.values.label))),target:valid.map(e=>labels.indexOf(text(e.values.target))),value:valid.map(e=>e.values.value)}}];
      }else{
        if(new Set(valid.map(e=>text(e.values.label))).size!==valid.length)throw Error('Labels must be unique; aggregate the source explicitly before this chart.');
        data=[{type:type==='donut'?'pie':type,labels:valid.map(e=>html(e.values.label)),values:valid.map(e=>e.values.value),...(type==='donut'?{hole:.55}:{}),...(['treemap','sunburst'].includes(type)?{ids:valid.map(e=>text(e.values.label)),parents:valid.map(e=>text(e.values.parent||'')),branchvalues:'remainder'}:{})}];
        if(['treemap','sunburst'].includes(type))quality.notes.push('Values represent each node’s own contribution; parents add their descendants.');
      }
    }else for(const [name,entries] of groups){
      const v=key=>entries.map(e=>key==='x'?plotValue(e.values[key]):e.values[key]),trace={name:html(name),customdata:entries.map(custom),hovertemplate:'%{customdata}<br>X: %{x}<br>Y: %{y}<extra>%{fullData.name}</extra>'};
      if(['line','area','scatter','bubble'].includes(type))Object.assign(trace,{type:'scatter',x:v('x'),y:v('y'),mode:['line','area'].includes(type)?'lines':'markers',connectgaps:false,...(type==='area'?{fill:'tozeroy'}:{}),marker:{...(type==='bubble'?{size:v('size').map(n=>Math.sqrt(n)),sizemode:'diameter',sizeref:Math.max(...v('size').map(n=>Math.sqrt(n)),1)/36}:{}),...(has('color')?{color:v('color'),colorscale,showscale:true}:{})}});
      else if(['bar','waterfall'].includes(type))Object.assign(trace,{type,x:v('x'),y:v('y')});
      else if(['candlestick','ohlc'].includes(type)){delete trace.hovertemplate;Object.assign(trace,{type,x:v('x'),open:v('open'),high:v('high'),low:v('low'),close:v('close'),text:entries.map(custom),hoverinfo:'x+y+text+name',increasing:{line:{color:'#24894b'}},decreasing:{line:{color:'#cd3f32'}}});layout.xaxis.rangeslider={visible:false};if(has('volume')){trace.yaxis='y';layout.yaxis.domain=[.28,1];layout.yaxis2={domain:[0,.18],title:{text:'Volume'}};data.push({type:'bar',x:v('x'),y:v('volume'),yaxis:'y2',name:'Volume',marker:{color:'#ee702a'},hovertemplate:'%{x}<br>Volume: %{y}<extra></extra>'});}}
      else if(['histogram','box','violin'].includes(type)){delete trace.hovertemplate;Object.assign(trace,{type,...(type==='histogram'?{x:v('y'),nbinsx:o.bins||30,bingroup:'examined-values'}:type==='box'?{y:v('y'),boxpoints:false}:{y:v('y'),points:false})});}
      else if(type==='histogram2d'){delete trace.hovertemplate;Object.assign(trace,{type,x:v('x'),y:v('y'),nbinsx:o.bins||30,nbinsy:o.bins||30,colorscale});}
      else if(['scatter3d','mesh3d'].includes(type)){delete trace.hovertemplate;Object.assign(trace,{type,x:v('x'),y:v('y'),z:v('z'),...(type==='mesh3d'?{opacity:.65}:{mode:'markers',marker:{size:4}}),text:entries.map(custom)});if(type==='mesh3d')quality.notes.push('Mesh connectivity is inferred by the renderer; these triangles are not observed measurements.');}
      else if(type==='polar'){delete trace.hovertemplate;Object.assign(trace,{type:'scatterpolar',r:v('y'),theta:v('x'),mode:'lines+markers'});}
      else if(type==='ternary'){delete trace.hovertemplate;Object.assign(trace,{type:'scatterternary',a:v('a'),b:v('b'),c:v('c'),mode:'markers'});}
      data.push(trace);
    }
    return {data,layout,quality,entries:valid,rows:valid.map(e=>e.row)};
  }

  const assets=new Map();
  function script(src,globalName){
    if(window[globalName])return Promise.resolve(window[globalName]);if(assets.has(src))return assets.get(src);
    const promise=new Promise((resolve,reject)=>{const element=document.createElement('script');element.src=src;element.onload=()=>window[globalName]?resolve(window[globalName]):reject(Error('Library did not initialize: '+globalName));element.onerror=()=>{assets.delete(src);element.remove();reject(Error('Local library could not load: '+globalName));};document.head.append(element);});assets.set(src,promise);return promise;
  }
  const loadPlotly=()=>script('/vendor/plotly/'+VERSIONS.plotly+'/plotly-strict.min.js','Plotly');
  const loadMap=()=>script('/vendor/maplibre/'+VERSIONS.maplibre+'/maplibre-gl-csp.js','maplibregl');
  const loadTIFF=()=>script('/vendor/geotiff/'+VERSIONS.geotiff+'/geotiff.js','GeoTIFF');
  const loadProj=()=>script('/vendor/proj4/'+VERSIONS.proj4+'/proj4.js','proj4');
  let active=null,remembered=null,openRequest=null,externalOperation=0;
  const el=(tag,attrs={},content)=>{const node=document.createElement(tag);for(const [k,v] of Object.entries(attrs)){if(k==='class')node.className=v;else node.setAttribute(k,v);}if(content!==undefined)node.textContent=content;return node;};
  function download(content,name,mime){const blob=content instanceof Blob?content:new Blob([content],{type:mime});const url=URL.createObjectURL(blob),a=el('a',{href:url,download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  function dispose(){externalOperation++;if(!active)return;try{remembered=getSpec(active);}catch{/* An incomplete draft has no restorable specification. */}active.generation++;active.renderVersion++;active.abort.abort();active.resizeObserver?.disconnect();if(active.map)active.map.remove();if(active.plot&&window.Plotly)window.Plotly.purge(active.plot);active.observer?.disconnect();active.imageURLs.forEach(url=>URL.revokeObjectURL(url));active=null;}
  async function api(path,body,signal){const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-QuantLab-Client':'dashboard'},...(signal?{signal}:{}),...(body===undefined?{}:{body:JSON.stringify(body)})});const data=await response.json();if(!response.ok)throw Error(data.error||'Request failed ('+response.status+').');return data;}
  function current(view){return active===view&&view.root.isConnected;}
  function notify(view,name,value){if(current(view)&&typeof view[name]==='function'){try{view[name](value);}catch(error){console.error('Explorer preview callback failed.',error);}}}
  function status(view,message,error=false){if(!current(view))return;view.q('#ex-status').textContent=message;view.q('#ex-status').classList.toggle('error-box',error);if(error)notify(view,'onError',Error(message));}
  function option(select,value,label){select.append(el('option',{value},label));}
  function defaultMappings(fields){
    const result={},choose=(key,re,kind)=>{const field=fields.find(f=>re.test(String(f.path.at(-1))))||fields.find(f=>kind&&f.type===kind);if(field)result[key]=field.path;};
    choose('x',/^(event_time|date|time|timestamp|observation_date)$/i,'time');choose('y',/^(close|value|price|interest|count|rating)$/i,'number');
    for(const key of ['open','high','low','close','volume','lat','lon','label','value','parent','target','location','geometry'])choose(key,key==='lat'?/^(lat|latitude)$/i:key==='lon'?/^(lon|lng|longitude)$/i:key==='location'?/^(iso_a3|adm0_a3|country_code|iso3)$/i:new RegExp('^'+key+'$','i'),key==='geometry'?'geometry':null);
    choose('group',/^(symbol|series_id|instrument_id|category)$/i);const nums=fields.filter(f=>f.type==='number');if(!result.x&&fields[0])result.x=fields[0].path;for(const [key,index] of [['z',2],['size',2],['a',0],['b',1],['c',2]])if(nums[index])result[key]=nums[index].path;
    return result;
  }
  function qualityText(q){return q?`${q.plotted.toLocaleString()} plotted · ${q.excluded.toLocaleString()} excluded · ${q.examined.toLocaleString()} examined / ${q.total.toLocaleString()} total${q.sampled_out?' · '+q.sampled_out.toLocaleString()+' not sampled':''}`:'';}
  function showQuality(view,q){view.q('#ex-quality').textContent=qualityText(q);view.q('#ex-quality-detail').textContent=q?[...Object.entries(q.reasons).map(([key,n])=>key+': '+n),...q.notes].join('\n'):'Render a view to inspect exclusions.';}
  function chartFields(view,reset=false){
    const type=view.q('#ex-type').value,container=view.q('#ex-mappings');container.replaceChildren();
    const defaults=defaultMappings(view.fields);if(reset)view.mappings=defaults;
    for(const key of TYPES[type].fields){const wrapper=el('div',{class:'field'}),select=el('select',{'data-mapping':key,id:'ex-field-'+key});wrapper.append(el('label',{for:select.id},FIELD_NAMES[key]),select);option(select,'','Choose field');
      view.fields.forEach((field,index)=>option(select,String(index),field.label+' · '+field.type));const selected=view.fields.findIndex(field=>samePath(field.path,view.mappings[key]));select.value=selected>=0?String(selected):'';
      select.addEventListener('change',()=>{if(select.value==='')delete view.mappings[key];else view.mappings[key]=view.fields[Number(select.value)].path;markDirty(view);});container.append(wrapper);
    }
    view.q('#ex-raster-options').hidden=!['raster','image'].includes(type);view.q('#ex-map-options').hidden=!MAP_TYPES.has(type)&&!['raster','image'].includes(type);markDirty(view);
  }
  function markDirty(view){view.dirty=true;if(view.result)status(view,'Settings changed · Render to update.');view.q('#ex-save').disabled=true;for(const id of ['ex-png','ex-svg','ex-csv'])view.q('#'+id).disabled=true;}
  function collectionChanged(view,reset=true){
    const value=view.q('#ex-collection').value,item=view.collections[Number(value)]||view.collections[0];view.collection=item;
    view.rows=item.kind==='records'?view.snapshot.records:readPath(view.raw,item.path);if(!Array.isArray(view.rows))view.rows=[];
    view.fields=discoverFields(view.rows);view.outputFields=view.fields;view.q('#ex-field-summary').textContent=view.rows.length.toLocaleString()+' rows · '+view.fields.length+' fields (types inspected in first 1,000 rows; 240-field limit)';
    updateCompatibility(view);chartFields(view,reset);view.page=0;renderTable(view,sampleRows(view.rows,1000).map(e=>e.row),true);
  }
  function updateCompatibility(view){const asset=typeof view.raw?.image_base64==='string'||view.snapshot.records.some(row=>row.image_sha256);for(const node of view.q('#ex-type').querySelectorAll('option')){const reason=compatibility(node.value,view.fields,asset);node.disabled=!!reason;node.textContent=TYPES[node.value].name+(reason?' · '+reason:'');}}
  function populateCollections(view){const select=view.q('#ex-collection'),previous=view.collection;select.replaceChildren();view.collections=[{kind:'records',path:[],label:'Normalized records',count:view.snapshot.records.length},...discoverCollections(view.raw).map(item=>({...item,kind:'raw',label:'Raw '+item.label}))];view.collections.forEach((item,index)=>option(select,String(index),item.label+' · '+item.count.toLocaleString()));const index=view.collections.findIndex(item=>previous&&item.kind===previous.kind&&samePath(item.path,previous.path));select.value=String(Math.max(0,index));}
  function snapshotMeta(view){const d=view.snapshot.dataset;view.q('#ex-provenance').textContent=[d.name||d.source_id,d.id,'Provider: '+d.source_id,'Retrieved: '+(d.fetched_at||'unknown'),'Records SHA-256: '+d.records_hash,'Raw SHA-256: '+d.raw_hash,d.simulated?'SIMULATED DATA':'',...(d.warnings||[])].filter(Boolean).join('\n');view.q('#ex-source').textContent=(d.simulated?'SIMULATED · ':'')+(d.source_id||'Saved snapshot')+' · retrieved '+(d.fetched_at||'unknown');}
  async function loadDataset(view,id,spec){
    externalOperation++;const generation=++view.generation;view.abort.abort();view.abort=new AbortController();clearRender(view);view.snapshot=null;view.busy=false;view.loading=true;view.raw=undefined;view.retainedRaw=undefined;view.rows=[];view.fields=[];view.q('#ex-provenance').replaceChildren();view.q('#ex-source').replaceChildren();setBusy(view,true);status(view,'Loading saved snapshot…');
    try{if(view.compact&&!spec)throw Error('A saved plot specification is required for this preview.');const snapshot=await view.api('/api/datasets/'+encodeURIComponent(id),undefined,view.abort.signal);if(!current(view)||generation!==view.generation)return;
      view.snapshot=snapshot;view.q('#ex-dataset').value=id;view.collection=null;snapshotMeta(view);populateCollections(view);collectionChanged(view);
      const raster=snapshot.records.some(row=>/image|raster/.test(row.record_type||'')&&row.image_sha256);view.q('#ex-type').value=raster?'image':view.fields.some(f=>f.type==='time')&&view.fields.some(f=>f.type==='number')?'line':'table';chartFields(view);
      if(spec){validateSpec(spec);if(spec.dataset_id!==id||spec.records_hash!==snapshot.dataset.records_hash||(spec.raw_hash&&spec.raw_hash!==snapshot.dataset.raw_hash))throw Error('Saved plot does not match this immutable dataset.');if(spec.collection==='raw'||['image','raster'].includes(spec.type))await loadRaw(view,false);if(!current(view)||generation!==view.generation)return;const index=view.collections.findIndex(item=>item.kind===spec.collection&&samePath(item.path,spec.collection_path));if(index<0)throw Error('Saved record collection is unavailable.');view.q('#ex-collection').value=String(index);collectionChanged(view);view.q('#ex-type').value=spec.type;view.mappings=structuredClone(spec.mappings);applyOptions(view,spec.options||{});chartFields(view);}
      status(view,'Saved snapshot loaded. Choose fields, then Render.');if(spec)await render(view);
    }catch(error){if(error.name!=='AbortError'&&current(view)&&generation===view.generation)status(view,error.message,true);}
    finally{if(current(view)&&generation===view.generation){view.loading=false;setBusy(view,view.busy);}}
  }
  async function loadRaw(view,update=true){
    if(view.raw!==undefined)return;const generation=view.generation;status(view,'Loading retained raw data…');const result=await view.api('/api/datasets/'+encodeURIComponent(view.snapshot.dataset.id)+'/raw',undefined,view.abort.signal);
    if(!current(view)||generation!==view.generation)return;if(result.dataset.raw_hash!==view.snapshot.dataset.raw_hash)throw Error('Raw-data identity differs from the selected snapshot.');view.retainedRaw=result.raw;view.raw=normalizeRetainedRaw(result.raw);populateCollections(view);updateCompatibility(view);if(update){collectionChanged(view,false);status(view,typeof view.raw==='string'?'Retained raw text; use normalized records to plot.':'Raw collections and retained assets are available.');}
  }
  const optionDefaults={title:'',limit:5000,sort_x:false,aggregation:'none',projection:'mercator',band:0,palette:'orange',raster_min:null,raster_max:null,raster_rgb:false,raster_map:false,x_scale:'linear',y_scale:'linear',bins:30};
  function applyOptions(view,options){for(const [key,fallback] of Object.entries(optionDefaults)){const node=view.q('[data-option="'+key+'"]');if(node){if(typeof fallback==='boolean')node.checked=options[key]??fallback;else node.value=options[key]??fallback??'';}}}
  function getSpec(view){const options={};for(const [key,fallback] of Object.entries(optionDefaults)){const node=view.q('[data-option="'+key+'"]');options[key]=typeof fallback==='boolean'?node.checked:typeof fallback==='number'?Number(node.value):fallback===null?(node.value===''?null:Number(node.value)):node.value;}
    const d=view.snapshot.dataset,spec={schema:'quantlab2.plot.v1',dataset_id:d.id,records_hash:d.records_hash,raw_hash:d.raw_hash,collection:view.collection.kind,collection_path:view.collection.path,type:view.q('#ex-type').value,mappings:{},options,renderer_versions:VERSIONS};for(const key of TYPES[spec.type].fields)if(view.mappings[key])spec.mappings[key]=view.mappings[key];return validateSpec(spec);
  }
  function clearRender(view){view.renderVersion++;view.mapReady=false;if(view.map){view.map.remove();view.map=null;}if(view.plot&&window.Plotly)window.Plotly.purge(view.plot);view.plot=null;view.canvas=null;view.raster=null;view.result=null;view.q('#ex-chart').replaceChildren();if(view.compact){view.q('#ex-chart').hidden=false;view.q('.explorer-table-panel').hidden=true;}view.q('#ex-map-legend').replaceChildren();view.q('#ex-pixel').replaceChildren();view.q('#ex-quality').replaceChildren();view.q('#ex-quality-detail').replaceChildren();view.q('#ex-table').replaceChildren();view.q('#ex-table-caption').replaceChildren();view.tableRows=[];view.imageURLs.forEach(url=>URL.revokeObjectURL(url));view.imageURLs=[];for(const id of ['ex-save','ex-png','ex-svg','ex-csv'])view.q('#'+id).disabled=true;}
  function theme(){const css=getComputedStyle(document.documentElement),get=k=>css.getPropertyValue(k).trim();return {paper_bgcolor:get('--panel'),plot_bgcolor:get('--panel'),font:{family:'Segoe UI, Arial, sans-serif',color:get('--text'),size:13},colorway:['#ee702a','#25895c','#4d8dd2','#b465bb','#a88a26','#7a7888'],margin:{l:65,r:35,t:55,b:65}};}
  async function render(view){
    if(view.busy||!view.snapshot)return;view.busy=true;setBusy(view,true);clearRender(view);const version=view.renderVersion,generation=view.generation;
    try{const spec=getSpec(view);view.root.setAttribute('data-plot-type',spec.type);if(view.compact){view.q('#ex-chart').hidden=spec.type==='table';view.q('.explorer-table-panel').hidden=spec.type!=='table';}status(view,'Rendering retained data…');let result;
      if(['image','raster'].includes(spec.type)){await loadRaw(view,false);if(!current(view)||generation!==view.generation)return;result=await renderAsset(view,spec,version);}
      else{result=buildPlot(view.rows,spec,view.snapshot.dataset);if(spec.type==='table')renderTable(view,result.rows);else if(MAP_TYPES.has(spec.type))await renderMap(view,result,spec,version);else{const Plotly=await loadPlotly();if(!current(view)||version!==view.renderVersion)return;const target=el('div',{class:'explorer-plot','aria-label':TYPES[spec.type].name,role:'img'});view.q('#ex-chart').append(target);view.plot=target;await Plotly.newPlot(target,result.data,{...theme(),...result.layout,autosize:true},{responsive:true,displaylogo:false,showLink:false,showSendToCloud:false,showEditInChartStudio:false,mathjax:null,modeBarButtonsToRemove:['sendDataToCloud','toImage']});}}
      if(!current(view)||version!==view.renderVersion)return;view.result=result;view.spec=spec;view.dirty=false;view.outputFields=['image','raster'].includes(spec.type)?discoverFields(result.rows):view.fields;showQuality(view,result.quality);if(spec.type!=='table'){view.page=0;renderTable(view,result.rows);}view.q('#ex-save').disabled=!!view.compact;view.q('#ex-png').disabled=spec.type==='table';view.q('#ex-svg').disabled=!view.plot;view.q('#ex-csv').disabled=!result.rows.length;status(view,'Rendered '+TYPES[spec.type].name.toLowerCase()+'.');notify(view,'onRendered',{dataset_id:spec.dataset_id,type:spec.type,quality:structuredClone(result.quality)});
    }catch(error){if(current(view)&&version===view.renderVersion){clearRender(view);showQuality(view,error.quality);status(view,error.message,true);}}
    finally{if(current(view)&&generation===view.generation){view.busy=false;setBusy(view,view.loading);}}
  }
  function setBusy(view,busy){view.root.setAttribute('aria-busy',String(!!busy));view.root.querySelectorAll('input,select,button').forEach(node=>node.disabled=busy);view.q('#ex-render').textContent=busy?'Working…':'Render';if(!busy){const ready=!!view.result&&!view.dirty;view.q('#ex-render').disabled=!view.snapshot;view.q('#ex-raw').disabled=!view.snapshot;view.q('#ex-spec').disabled=!view.snapshot;view.q('#ex-save').disabled=!!view.compact||!ready;view.q('#ex-png').disabled=!ready||(!view.plot&&!view.canvas&&!view.map);view.q('#ex-svg').disabled=!ready||!view.plot;view.q('#ex-csv').disabled=!ready||!view.result.rows.length;view.q('#ex-table-prev').disabled=!view.page;view.q('#ex-table-next').disabled=(view.page+1)*50>=(view.tableRows?.length||0);}}
  function renderTable(view,rows,preview=false){
    view.tableRows=rows;const columns=(view.outputFields||view.fields).filter(f=>f.type!=='geometry').slice(0,24),table=view.q('#ex-table');table.replaceChildren();const start=(view.page||0)*50,selected=rows.slice(start,start+50);const head=el('thead'),tr=el('tr');tr.append(el('th',{},'Row'));for(const col of columns)tr.append(el('th',{},col.label));head.append(tr);table.append(head);const body=el('tbody');selected.forEach((row,index)=>{const line=el('tr');line.append(el('td',{},String(start+index)));for(const col of columns){const value=readPath(row,col.path),cell=el('td',{},text(value).slice(0,600));cell.title=text(value).slice(0,3000);line.append(cell);}body.append(line);});table.append(body);
    view.q('#ex-table-caption').textContent=(preview?'Collection preview · first 1,000 sampled rows · ':'Plotted rows · ')+(rows.length?`${start+1}–${Math.min(start+50,rows.length)} / ${rows.length.toLocaleString()}`:'No rows')+(view.fields.length>24?' · first 24 fields; CSV includes all fields':'');view.q('#ex-table-prev').disabled=start===0;view.q('#ex-table-next').disabled=start+50>=rows.length;
  }
  const palette=(t,name='orange')=>{const stops=name==='viridis'?[[68,1,84],[59,82,139],[33,145,140],[94,201,98],[253,231,37]]:[[255,244,223],[238,112,42],[107,36,0]],n=Math.max(0,Math.min(1,t))*(stops.length-1),i=Math.min(stops.length-2,Math.floor(n)),f=n-i;return stops[i].map((v,k)=>Math.round(v*(1-f)+stops[i+1][k]*f));};
  function valueColor(value,min,max,name){const c=palette(max===min?.5:(value-min)/(max-min),name);return '#'+c.map(n=>n.toString(16).padStart(2,'0')).join('');}
  async function baseCountries(view){if(!view.countries){const response=await fetch('/vendor/natural-earth/5.1.1/countries.geojson',{credentials:'same-origin',signal:view.abort.signal});if(!response.ok)throw Error('Offline country basemap is missing.');view.countries=await response.json();}return view.countries;}
  function mapFitPadding(target,maximum=65){const {width,height}=target.getBoundingClientRect();if(!Number.isFinite(width)||!Number.isFinite(height)||width<=0||height<=0)throw Error('The map has no visible area. Expand the result panel and reopen the chart.');return Math.min(maximum,Math.floor(Math.min(width,height)*.15));}
  async function newMap(view,spec,version){
    const [maplibre,countries]=await Promise.all([loadMap(),baseCountries(view)]);if(!current(view)||version!==view.renderVersion)return null;
    maplibre.setWorkerUrl('/vendor/maplibre/'+VERSIONS.maplibre+'/maplibre-gl-csp-worker.js');
    const target=el('div',{class:'explorer-map',role:'region','aria-label':'Interactive '+(spec.type==='globe'||spec.options.projection==='globe'?'globe':'map')});view.q('#ex-chart').append(target);
    const dark=document.documentElement.dataset.theme==='dark',map=new maplibre.Map({container:target,style:{version:8,projection:{type:spec.type==='globe'||spec.options.projection==='globe'?'globe':'mercator'},sources:{countries:{type:'geojson',data:countries,attribution:'Natural Earth · public domain · contemporary boundaries'}},layers:[{id:'ocean',type:'background',paint:{'background-color':dark?'#16202b':'#e6eef1'}},{id:'land',type:'fill',source:'countries',paint:{'fill-color':dark?'#353730':'#e4ddca'}},{id:'borders',type:'line',source:'countries',paint:{'line-color':dark?'#67685b':'#aaa18d','line-width':.6}}]},center:[-35,30],zoom:1,attributionControl:{compact:false},canvasContextAttributes:{preserveDrawingBuffer:true},maxZoom:16});view.map=map;
    map.addControl(new maplibre.NavigationControl({visualizePitch:true}),'top-right');map.addControl(new maplibre.ScaleControl({unit:'metric'}),'bottom-left');
    await new Promise((resolve,reject)=>{const timeout=setTimeout(()=>reject(Error('Map could not initialize. Check WebGL support.')),15000);map.once('load',()=>{clearTimeout(timeout);resolve();});map.once('error',event=>{clearTimeout(timeout);reject(Error(event.error?.message||'Local map failed to initialize.'));});});
    if(!current(view)||version!==view.renderVersion)return null;view.mapReady=true;
    if(view.compact){const box=target.getBoundingClientRect();if(box.width>0&&box.height>0){view.resizeWidth=box.width;view.resizeHeight=box.height;map.resize();}}
    return {map,countries,maplibre};
  }
  function legend(view,min,max,label){view.q('#ex-map-legend').textContent=label+' · '+Number(min).toPrecision(5)+' → '+Number(max).toPrecision(5);}
  function trackFeatures(result,spec){
    const groups=new Map(),tracks=[];
    for(const entry of [...result.entries,...(result.rejected||[])].sort((a,b)=>a.index-b.index)){const key=text(entry.values.group??'Track');if(!groups.has(key))groups.set(key,[]);groups.get(key).push(entry);}
    for(const [name,entries] of groups){let segment=[];const flush=()=>{if(spec.options.sort_x&&spec.mappings.x)segment.sort((a,b)=>(numeric(a.values.x)??dateValue(a.values.x)??0)-(numeric(b.values.x)??dateValue(b.values.x)??0));if(segment.length>=2)tracks.push({type:'Feature',properties:{label:name},geometry:{type:'LineString',coordinates:segment.map(e=>[e.values.lon,e.values.lat])}});segment=[];};for(const entry of entries){if(entry.reason)flush();else segment.push(entry);}flush();}
    return tracks;
  }
  async function renderMap(view,result,spec,version){
    const context=await newMap(view,spec,version);if(!context)return;const {map,countries,maplibre}=context,o=spec.options;
    let features=result.geojson.features;
    if(spec.type==='choropleth'){
      const aggregation=o.aggregation||'none',byCode=new Map();for(const entry of result.entries){const code=text(entry.values.location).trim().toUpperCase();if(!byCode.has(code))byCode.set(code,[]);byCode.get(code).push(entry);}
      if(aggregation==='none'&&[...byCode.values()].some(values=>values.length>1))throw Error('Duplicate countries need an explicit sum, mean or count aggregation.');
      const matched=new Set();features=[];
      for(const country of countries.features){const entries=(/^[A-Z]{3}$/.test(country.properties.ISO_A3)?byCode.get(country.properties.ISO_A3):undefined)||byCode.get(country.properties.ADM0_A3);if(!entries)continue;entries.forEach(e=>matched.add(e.index));const values=entries.map(e=>e.values.value),value=aggregation==='count'?values.length:aggregation==='sum'?values.reduce((a,b)=>a+b,0):aggregation==='mean'?values.reduce((a,b)=>a+b,0)/values.length:values[0];features.push({type:'Feature',id:features.length,geometry:country.geometry,properties:{label:country.properties.ADMIN,value,hover:country.properties.ADMIN+'\n'+value+'\nRows: '+entries.map(e=>e.index).join(', ')}});}
      const unmatched=result.entries.length-matched.size;if(unmatched){result.quality.plotted-=unmatched;result.quality.excluded+=unmatched;result.quality.reasons['Unmatched country code']=unmatched;result.entries=result.entries.filter(e=>matched.has(e.index));result.rows=result.entries.map(e=>e.row);}result.quality.notes.push('Country boundaries: Natural Earth 5.1.1, contemporary reference; '+aggregation+' aggregation.');
      if(!features.length)throw Object.assign(Error('No ISO-3 / ADM0 country codes matched the offline basemap.'),{quality:result.quality});
    }
    const values=features.map(f=>numeric(f.properties.value)).filter(v=>v!==null),min=values.length?Math.min(...values):0,max=values.length?Math.max(...values):1;
    features=features.map(feature=>({...feature,properties:{...feature.properties,_color:numeric(feature.properties.value)===null?'#ee702a':valueColor(feature.properties.value,min,max,o.palette)}}));
    let coordinateCount=0;const count=value=>{if(!Array.isArray(value))return;if(typeof value[0]==='number')coordinateCount++;else value.forEach(count);};features.forEach(feature=>count(feature.geometry.coordinates));if(coordinateCount>300000)throw Error('Map exceeds 300,000 retained vertices; choose fewer observations or simpler geometry.');
    const collection={type:'FeatureCollection',features};map.addSource('observations',{type:'geojson',data:collection});
    map.addLayer({id:'observation-areas',type:'fill',source:'observations',filter:['==',['geometry-type'],'Polygon'],paint:{'fill-color':['get','_color'],'fill-opacity':.7}});
    map.addLayer({id:'observation-lines',type:'line',source:'observations',filter:['==',['geometry-type'],'LineString'],paint:{'line-color':['get','_color'],'line-width':2.5}});
    map.addLayer({id:'observation-points',type:'circle',source:'observations',filter:['==',['geometry-type'],'Point'],paint:{'circle-color':['get','_color'],'circle-radius':6,'circle-stroke-width':1.5,'circle-stroke-color':'#171310','circle-opacity':.88}});
    if(spec.type==='tracks'){
      const tracks=trackFeatures(result,spec);
      map.addSource('tracks',{type:'geojson',data:{type:'FeatureCollection',features:tracks}});map.addLayer({id:'track-lines',type:'line',source:'tracks',paint:{'line-color':'#ee702a','line-width':2}});result.quality.notes.push('Straight segments connect retained samples within each group; invalid rows break that group’s track. Unexamined intermediate paths are unknown.');
    }
    const layers=['observation-points','observation-lines','observation-areas'];map.on('click',event=>{const hit=map.queryRenderedFeatures(event.point,{layers})[0];if(hit){const content=el('div',{class:'explorer-popup'},text(hit.properties.hover).replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&'));new maplibre.Popup({maxWidth:'360px'}).setLngLat(event.lngLat).setDOMContent(content).addTo(map);}});map.on('mousemove',event=>{map.getCanvas().style.cursor=map.queryRenderedFeatures(event.point,{layers}).length?'pointer':'';});
    if(values.length)legend(view,min,max,spec.mappings.value?pathName(spec.mappings.value):'Value');
    const points=features.filter(f=>f.geometry.type==='Point').map(f=>f.geometry.coordinates);if(points.length===1)map.flyTo({center:points[0],zoom:Math.min(initialMapZoom(spec,5),map.getMaxZoom()),duration:0});else if(points.length>1){const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);if(Math.max(...xs)-Math.min(...xs)<170&&Math.max(...ys)<85&&Math.min(...ys)>-85)map.fitBounds([[Math.min(...xs),Math.min(...ys)],[Math.max(...xs),Math.max(...ys)]],{padding:mapFitPadding(map.getCanvas()),maxZoom:initialMapZoom(spec,10),duration:0});}
  }
  function imageDimensions(bytes){
    const data=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    if(bytes.length>=24&&bytes[0]===137&&bytes[1]===80&&bytes[2]===78&&bytes[3]===71)return {width:data.getUint32(16),height:data.getUint32(20),mime:'image/png'};
    if(bytes[0]===255&&bytes[1]===216){let offset=2;while(offset+9<bytes.length){if(bytes[offset]!==255){offset++;continue;}const marker=bytes[offset+1];offset+=2;if(marker===217||marker===218)break;if(marker===1||(marker>=208&&marker<=215))continue;const length=data.getUint16(offset);if(length<2||offset+length>bytes.length)break;if([192,193,194,195,197,198,199,201,202,203,205,206,207].includes(marker))return {width:data.getUint16(offset+5),height:data.getUint16(offset+3),mime:'image/jpeg'};offset+=length;}}
    return null;
  }
  function boundedDimensions(width,height,bands=4){if(!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||width>16384||height>16384||width*height>64000000||bands>16||width*height*bands>256000000)throw Error('Image exceeds the local decode bounds (16,384 per side, 64 million pixels, 256 million band samples).');}
  function assetBytes(raw){const encoded=raw?.image_base64;if(typeof encoded!=='string'||encoded.length>24*1024*1024||!encoded.length||encoded.length%4||!/^[A-Za-z0-9+/]*={0,2}$/.test(encoded))throw Error('This snapshot has no bounded retained PNG, JPEG or TIFF asset. Fetch an image asset in Sources first.');const binary=atob(encoded),bytes=new Uint8Array(binary.length);for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);return bytes;}
  function projectionDefinition(crs){
    if(crs===4326)return 'EPSG:4326';if(crs===3857)return 'EPSG:3857';
    if(crs>=32601&&crs<=32660)return '+proj=utm +zone='+(crs-32600)+' +datum=WGS84 +units=m +no_defs';
    if(crs>=32701&&crs<=32760)return '+proj=utm +zone='+(crs-32700)+' +south +datum=WGS84 +units=m +no_defs';
    throw Error('This raster CRS is not supported for geographic placement. Use the native pixel view.');
  }
  function rasterTransform(image){
    const matrix=image.fileDirectory.getValue('ModelTransformation');
    if(matrix){if(matrix.length!==16||![...matrix].every(Number.isFinite)||matrix[12]||matrix[13]||matrix[15]!==1)throw Error('Unsupported projective raster transform.');return [matrix[3],matrix[0],matrix[1],matrix[7],matrix[4],matrix[5]];}
    const ties=image.fileDirectory.getValue('ModelTiepoint'),resolution=image.getResolution();if(!ties||ties.length<6||ties.length%6||!resolution.slice(0,2).every(Number.isFinite))throw Error('No usable raster tiepoint / pixel scale.');
    // ModelTiepoint can refer to any raster i/j, rather than the top-left pixel.
    const transform=[ties[3]-ties[0]*resolution[0],resolution[0],0,ties[4]-ties[1]*resolution[1],0,resolution[1]];
    for(let i=0;i<ties.length;i+=6){const x=transform[0]+ties[i]*transform[1],y=transform[3]+ties[i+1]*transform[5];if(Math.abs(x-ties[i+3])>1e-6+Math.abs(x)*1e-9||Math.abs(y-ties[i+4])>1e-6+Math.abs(y)*1e-9)throw Error('Raster tiepoints do not define one consistent affine transform.');}
    return transform;
  }
  function rgbPixels(rgb,width,height,{photometric=2,bits=[8,8,8],sampleFormat=[1]}={}){
    const channels=rgb.length/(width*height);if(!ArrayBuffer.isView(rgb)||![3,4].includes(channels))throw Error('RGB decoder did not return packed pixels.');let maximum=255;
    if(photometric===2){if(sampleFormat.some(v=>v!==1)||bits.some(v=>![8,16].includes(v))||new Set(bits).size!==1)throw Error('RGB display supports uniform unsigned 8-bit or 16-bit channels. Use individual bands for other formats.');maximum=2**bits[0]-1;}
    else if(rgb.BYTES_PER_ELEMENT!==1)throw Error('This photometric conversion did not produce 8-bit RGB pixels. Use a scalar band.');
    const rgba=new Uint8ClampedArray(width*height*4);for(let i=0;i<width*height;i++){for(let band=0;band<3;band++)rgba[4*i+band]=Math.round(rgb[channels*i+band]/maximum*255);rgba[4*i+3]=channels===4?Math.round(rgb[channels*i+3]/maximum*255):255;}return rgba;
  }
  function projectCoordinates(coords,crs,proj=window.proj4){if(!Array.isArray(coords)||coords.length<2||!coords.slice(0,2).every(Number.isFinite))throw Error('Invalid projected coordinates.');if(crs===4326)return coords.slice(0,2);if(!proj)throw Error('Local projection library is unavailable.');return proj(projectionDefinition(crs),'EPSG:4326',coords.slice(0,2));}
  function canvasImage(view,canvas){canvas.className='explorer-raster';canvas.setAttribute('aria-label','Retained image pixels');canvas.setAttribute('role','img');view.canvas=canvas;view.q('#ex-chart').append(canvas);}
  async function renderAsset(view,spec,version){
    const bytes=assetBytes(view.raw),record=view.snapshot.records.find(row=>row.image_sha256)||view.snapshot.records[0]||{},expected=record.image_sha256||view.raw.image_sha256;
    if(expected&&window.crypto?.subtle){const digest=await window.crypto.subtle.digest('SHA-256',bytes),actual=[...new Uint8Array(digest)].map(n=>n.toString(16).padStart(2,'0')).join('');if(actual!==expected)throw Error('Retained image bytes do not match their SHA-256 identity.');}
    const canvas=el('canvas'),q={total:1,examined:1,sampled_out:0,plotted:1,excluded:0,reasons:{},notes:[]};let raster;
    const dimensions=imageDimensions(bytes);
    if(dimensions){boundedDimensions(dimensions.width,dimensions.height);const scale=Math.min(1,1024/Math.max(dimensions.width,dimensions.height));canvas.width=Math.max(1,Math.round(dimensions.width*scale));canvas.height=Math.max(1,Math.round(dimensions.height*scale));const image=new Image(),url=URL.createObjectURL(new Blob([bytes],{type:dimensions.mime}));view.imageURLs.push(url);await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('Retained image cannot be decoded.'));image.src=url;});if(!current(view)||version!==view.renderVersion)return;canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);
      const geo=record.georeferencing||view.raw.georeferencing;raster={canvas,width:dimensions.width,height:dimensions.height,crs:geo?.crs==='EPSG:4326'?4326:null,transform:geo?.gdal_geotransform,values:null};q.notes.push('Rendered image colors are not calibrated physical measurements.');
    }else{
      const isTIFF=bytes.length>4&&((bytes[0]===73&&bytes[1]===73&&(bytes[2]===42||bytes[2]===43))||(bytes[0]===77&&bytes[1]===77&&(bytes[3]===42||bytes[3]===43)));if(!isTIFF)throw Error('Only retained PNG, JPEG and TIFF assets are supported.');
      const GeoTIFF=await loadTIFF(),tiff=await GeoTIFF.fromArrayBuffer(bytes.buffer),image=await tiff.getImage(),width=image.getWidth(),height=image.getHeight(),bands=image.getSamplesPerPixel();boundedDimensions(width,height,bands);const bits=image.fileDirectory.getValue('BitsPerSample'),expanded=width*height*(Array.isArray(bits)||ArrayBuffer.isView(bits)?[...bits].reduce((a,b)=>a+b,0):Number(bits)*bands)/8;if(!Number.isFinite(expanded)||expanded>128*1024*1024)throw Error('TIFF expands beyond the 128 MiB local decode bound.');const scale=Math.min(1,1024/Math.max(width,height));canvas.width=Math.max(1,Math.round(width*scale));canvas.height=Math.max(1,Math.round(height*scale));
      const keys=image.getGeoKeys()||{},crs=Number(keys.ProjectedCSTypeGeoKey||keys.GeographicTypeGeoKey)||null,nodata=await image.getGDALNoData();let transform=null;
      try{transform=rasterTransform(image);if(transform[2]||transform[4])q.notes.push('Rotated affine georeferencing is retained; placement uses its complete transform.');}catch{q.notes.push('No usable affine georeferencing; native pixel view only.');}
      let values=null,rgba=new Uint8ClampedArray(canvas.width*canvas.height*4),invalid=0,min=Infinity,max=-Infinity;
      if(spec.options.raster_rgb){const rgb=await image.readRGB({width:canvas.width,height:canvas.height,interleave:true,enableAlpha:true,resampleMethod:'nearest'}),bitValues=Array.isArray(bits)||ArrayBuffer.isView(bits)?[...bits]:[Number(bits)],format=image.fileDirectory.getValue('SampleFormat'),formats=Array.isArray(format)||ArrayBuffer.isView(format)?[...format]:[Number(format||1)];rgba=rgbPixels(rgb,canvas.width,canvas.height,{photometric:image.fileDirectory.getValue('PhotometricInterpretation'),bits:bitValues,sampleFormat:formats});q.notes.push('RGB uses TIFF photometric conversion; unsigned 16-bit RGB scales its full range to 8-bit. No physical band calibration; decoder alpha is retained, separate nodata tags are not applied to RGB.');}
      else{const band=spec.options.band||0;if(band>=bands)throw Error('Band '+band+' is unavailable; this TIFF has '+bands+' bands (zero-based).');const sampled=await image.readRasters({samples:[band],width:canvas.width,height:canvas.height,resampleMethod:'nearest'});values=sampled[0];for(const value of values){if(!Number.isFinite(value)||nodata!==null&&nodata!==undefined&&value===nodata){invalid++;continue;}min=Math.min(min,value);max=Math.max(max,value);}if(min===Infinity)throw Error('Selected band contains only missing / nodata pixels.');const low=spec.options.raster_min??min,high=spec.options.raster_max??max;if(low>high)throw Error('Invalid raster range.');for(let i=0;i<values.length;i++){const value=values[i];if(!Number.isFinite(value)||nodata!==null&&nodata!==undefined&&value===nodata)continue;const color=palette(high===low?.5:(value-low)/(high-low),spec.options.palette);rgba.set([...color,255],i*4);}legend(view,low,high,'Band '+band+' · raw pixel units');q.notes.push('Band '+band+' sampled minimum '+min+' · maximum '+max+' · '+invalid+' nodata / invalid pixels.');}
      canvas.getContext('2d').putImageData(new ImageData(rgba,canvas.width,canvas.height),0,0);raster={canvas,width,height,crs,transform,values,nodata,pixelIsPoint:keys.GTRasterTypeGeoKey===2};q.notes.push('TIFF '+width+' × '+height+' · '+bands+' bands · CRS '+(crs?'EPSG:'+crs:'unknown')+'.');
    }
    if(!current(view)||version!==view.renderVersion)return;raster.canvas=canvas;view.raster=raster;view.canvas=canvas;
    q.notes.push('Display '+canvas.width+' × '+canvas.height+' from '+raster.width+' × '+raster.height+' pixels; nearest-neighbor TIFF sampling, browser image scaling. Raw bytes remain retained.');
    if(spec.options.raster_map)await renderRasterMap(view,raster,spec,version);else canvasImage(view,canvas);
    if(raster.crs&&raster.transform)await loadProj();
    canvas.addEventListener('mousemove',event=>{const rect=canvas.getBoundingClientRect(),x=Math.min(canvas.width-1,Math.max(0,Math.floor((event.clientX-rect.left)*canvas.width/rect.width))),y=Math.min(canvas.height-1,Math.max(0,Math.floor((event.clientY-rect.top)*canvas.height/rect.height))),sourceX=(x+.5)*raster.width/canvas.width,sourceY=(y+.5)*raster.height/canvas.height;let info='Display pixel '+x+', '+y+' · source '+sourceX.toFixed(1)+', '+sourceY.toFixed(1);if(raster.values){const value=raster.values[y*canvas.width+x];info+=' · value '+(!Number.isFinite(value)||value===raster.nodata?'nodata':value);}if(raster.transform){const t=raster.transform,px=sourceX-(raster.pixelIsPoint?.5:0),py=sourceY-(raster.pixelIsPoint?.5:0),world=[t[0]+px*t[1]+py*t[2],t[3]+px*t[4]+py*t[5]];info+=' · native '+world.map(v=>v.toFixed(3)).join(', ');try{info+=' · lon/lat '+projectCoordinates(world,raster.crs).map(v=>v.toFixed(5)).join(', ');}catch{/* Unknown CRS remains in native pixel coordinates. */}}view.q('#ex-pixel').textContent=info;});
    return {data:[],layout:{},quality:q,entries:view.snapshot.records.map((row,index)=>({row,index})),rows:view.snapshot.records};
  }
  async function renderRasterMap(view,raster,spec,version){
    if(!raster.transform||!raster.crs)throw Error('No supported georeferencing. Uncheck geographic overlay to inspect native pixels.');
    const proj=await loadProj(),definition=projectionDefinition(raster.crs),t=[...raster.transform],toNative=proj('EPSG:3857',definition);if(raster.pixelIsPoint){t[0]-=.5*(t[1]+t[2]);t[3]-=.5*(t[4]+t[5]);}const det=t[1]*t[5]-t[2]*t[4];if(!det)throw Error('Raster affine transform is singular.');
    const world=(x,y)=>[t[0]+x*t[1]+y*t[2],t[3]+x*t[4]+y*t[5]],perimeter=[];for(let i=0;i<=64;i++){const f=i/64;perimeter.push([raster.width*f,0],[raster.width,raster.height*f],[raster.width*(1-f),raster.height],[0,raster.height*(1-f)]);}const corners=perimeter.map(([x,y])=>projectCoordinates(world(x,y),raster.crs,proj));
    if(corners.some(p=>!p.every(Number.isFinite)||Math.abs(p[0])>180||Math.abs(p[1])>85.05112878))throw Error('Raster lies outside supported Mercator bounds. Native pixels remain available.');
    const west=Math.min(...corners.map(p=>p[0])),east=Math.max(...corners.map(p=>p[0])),south=Math.min(...corners.map(p=>p[1])),north=Math.max(...corners.map(p=>p[1]));if(east-west>170||east<=west||north<=south)throw Error('Antimeridian / global raster placement needs a tiled asset. Use native pixels.');
    const merc=coords=>proj('EPSG:4326','EPSG:3857',coords),nw=merc([west,north]),se=merc([east,south]),output=el('canvas');output.width=Math.min(1024,raster.canvas.width);output.height=Math.min(1024,raster.canvas.height);const context=output.getContext('2d'),pixels=context.createImageData(output.width,output.height),source=raster.canvas.getContext('2d').getImageData(0,0,raster.canvas.width,raster.canvas.height).data;
    // Warp each output pixel into the source CRS; a rectangular stretch would misplace it.
    for(let y=0;y<output.height;y++){if(y%32===0){await new Promise(resolve=>setTimeout(resolve,0));if(!current(view)||version!==view.renderVersion)return;}for(let x=0;x<output.width;x++){const mx=nw[0]+(x+.5)/output.width*(se[0]-nw[0]),my=nw[1]+(y+.5)/output.height*(se[1]-nw[1]),native=toNative.forward([mx,my]),dx=native[0]-t[0],dy=native[1]-t[3],px=(dx*t[5]-dy*t[2])/det,py=(dy*t[1]-dx*t[4])/det,sx=Math.floor(px/raster.width*raster.canvas.width),sy=Math.floor(py/raster.height*raster.canvas.height);if(sx>=0&&sy>=0&&sx<raster.canvas.width&&sy<raster.canvas.height)pixels.data.set(source.subarray((sy*raster.canvas.width+sx)*4,(sy*raster.canvas.width+sx)*4+4),(y*output.width+x)*4);}}
    context.putImageData(pixels,0,0);const created=await newMap(view,spec,version);if(!created)return;created.map.addSource('raster-pixels',{type:'canvas',canvas:output,animate:false,coordinates:[[west,north],[east,north],[east,south],[west,south]]});created.map.addLayer({id:'raster-image',type:'raster',source:'raster-pixels',paint:{'raster-opacity':.85,'raster-resampling':'nearest'}},'borders');created.map.fitBounds([[west,south],[east,north]],{padding:mapFitPadding(created.map.getCanvas(),50),maxZoom:initialMapZoom(spec,12),duration:0});
  }
  function blobFromURL(url){const match=/^data:([^;,]+)(;base64)?,([\s\S]*)$/.exec(url.replace(';charset=utf-8',''));if(!match)throw Error('Renderer returned an invalid image.');if(match[2]){const binary=atob(match[3]),bytes=new Uint8Array(binary.length);for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);return new Blob([bytes],{type:match[1]});}return new Blob([decodeURIComponent(match[3])],{type:match[1]});}
  async function exportImage(view,format){
    if(view.busy||view.dirty||!view.result)return;view.busy=true;setBusy(view,true);const version=view.renderVersion,generation=view.generation;
    try{
      const name='QuantLab2-'+view.spec.type+'-'+view.spec.dataset_id.slice(0,8);
      if(format==='svg'){if(!view.plot)throw Error('SVG is available for chart views. Maps and raster pixels export as PNG.');const image=await window.Plotly.toImage(view.plot,{format:'svg',width:1200,height:800});if(current(view)&&version===view.renderVersion)download(blobFromURL(image),name+'.svg','image/svg+xml');status(view,'SVG exported. WebGL traces are embedded raster images.');return;}
      let source;
      if(view.map){if(!view.map.loaded())await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Map is not ready to export.')),5000);view.map.once('idle',()=>{clearTimeout(timer);resolve();});});source=view.map.getCanvas();}
      else if(view.plot){const data=await window.Plotly.toImage(view.plot,{format:'png',width:1200,height:800,scale:1}),image=new Image();await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('Chart image could not decode.'));image.src=data;});source=image;}
      else source=view.canvas;
      if(!source)throw Error('Render an image first.');if(!current(view)||version!==view.renderVersion)return;
      const width=source.width||source.naturalWidth,height=source.height||source.naturalHeight,canvas=el('canvas');canvas.width=width;canvas.height=height+110;const ctx=canvas.getContext('2d');ctx.fillStyle=getComputedStyle(document.documentElement).getPropertyValue('--panel').trim();ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(source,0,0,width,height);ctx.fillStyle=getComputedStyle(document.documentElement).getPropertyValue('--text').trim();ctx.font='13px Segoe UI, Arial';const lines=[view.spec.options.title||TYPES[view.spec.type].name,'QuantLab2 · '+view.snapshot.dataset.source_id+' · dataset '+view.spec.dataset_id,qualityText(view.result.quality),view.map?'Natural Earth · public domain · contemporary boundaries; source observations retain their own rights.':'Records SHA-256: '+view.spec.records_hash];lines.forEach((line,index)=>ctx.fillText(line,16,height+23+index*22,width-32));const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));if(!current(view)||version!==view.renderVersion)return;if(!blob)throw Error('Canvas export failed.');download(blob,name+'.png','image/png');status(view,'PNG exported with source and quality details.');
    }catch(error){if(generation===view.generation)status(view,error.message,true);}finally{if(current(view)&&generation===view.generation){view.busy=false;setBusy(view,view.loading);}}
  }
  async function savedChoices(view){const selected=view.q('#ex-saved').value;try{const plots=await view.api('/api/plots');if(!current(view))return;const select=view.q('#ex-saved');select.replaceChildren();option(select,'','Saved plots');plots.forEach(plot=>option(select,plot.id,plot.name+' · '+plot.created_at));select.value=plots.some(plot=>plot.id===selected)?selected:'';}catch(error){status(view,'Saved plots: '+error.message,true);}}
  function input(label,key,type='text',extra=''){return `<div class="field"><label for="ex-opt-${key}">${html(label)}</label><input id="ex-opt-${key}" data-option="${key}" type="${type}" ${extra}></div>`;}
  function selectOption(label,key,options){return `<div class="field"><label for="ex-opt-${key}">${html(label)}</label><select id="ex-opt-${key}" data-option="${key}">${options.map(([value,name])=>`<option value="${html(value)}">${html(name)}</option>`).join('')}</select></div>`;}
  function mount(container,options={}){
    dispose();const root=el('section',{class:'explorer','aria-label':'Data explorer'});container.replaceChildren(root);
    root.innerHTML=`<div class="page-heading"><h1>Data explorer</h1><a class="button ghost" href="#catalog">Sources</a></div>
      <section class="panel"><div class="panel-body explorer-datasets"><div class="field"><label for="ex-search">Find a snapshot</label><input id="ex-search" type="search" placeholder="Name or provider"></div><div class="field"><label for="ex-dataset">Saved snapshot</label><select id="ex-dataset"></select></div><div class="field"><label for="ex-saved">Reopen a plot</label><select id="ex-saved"><option value="">Saved plots</option></select></div><label class="button ghost explorer-file">Import plot JSON<input id="ex-spec-file" type="file" accept=".json,application/json"></label></div></section>
      <p id="ex-source" class="small-text muted"></p><div class="explorer-layout"><section class="panel explorer-controls" id="ex-controls"><div class="panel-heading"><h2>View</h2></div><div class="panel-body"><div class="field"><label for="ex-collection">Record collection</label><select id="ex-collection"></select></div><button type="button" class="button ghost small" id="ex-raw">Inspect retained raw data / assets</button><p id="ex-field-summary" class="small-text muted"></p><div class="field"><label for="ex-type">Visualization</label><select id="ex-type">${Object.entries(TYPES).map(([id,item])=>`<option value="${id}">${html(item.name)}</option>`).join('')}</select></div><div id="ex-mappings"></div>
      <details class="explorer-options"><summary>Options</summary>${input('Title','title','text','maxlength="180"')}${input('Maximum examined rows','limit','number','min="100" max="20000" step="100"')}${selectOption('Duplicate grid / country aggregation','aggregation',[['none','None · reject duplicates'],['sum','Sum'],['mean','Mean'],['count','Count']])}${selectOption('X scale','x_scale',[['linear','Linear / inferred date or category'],['log','Log']])}${selectOption('Y scale','y_scale',[['linear','Linear'],['log','Log']])}${input('Histogram bin target','bins','number','min="2" max="200"')}${selectOption('Palette','palette',[['orange','Orange'],['viridis','Viridis']])}<label class="check-label"><input type="checkbox" data-option="sort_x">Sort by X before plotting</label><p class="small-text muted">Row limits use evenly spaced samples including both endpoints. Aggregations apply to examined rows.</p></details>
      <div id="ex-map-options" hidden>${selectOption('Projection','projection',[['mercator','2D · Mercator'],['globe','3D · Globe']])}</div><div id="ex-raster-options" hidden>${input('Band (zero-based)','band','number','min="0" max="15"')}${input('Display minimum · blank: sampled min','raster_min','number','step="any"')}${input('Display maximum · blank: sampled max','raster_max','number','step="any"')}<label class="check-label"><input type="checkbox" data-option="raster_rgb">TIFF RGB photometric conversion</label><label class="check-label"><input type="checkbox" data-option="raster_map">Place georeferenced pixels on map</label><p class="small-text muted">Display is limited to 1,024 pixels per side. Native pixels remain available when geographic placement is unsupported.</p></div><button type="button" id="ex-render" class="button primary">Render</button></div></section>
      <section class="explorer-output"><section class="panel"><div class="panel-heading explorer-toolbar"><h2>Plot</h2><div class="form-actions"><button type="button" id="ex-save" class="button primary small" disabled>Save plot</button><button type="button" id="ex-spec" class="button ghost small">Spec JSON</button><button type="button" id="ex-png" class="button ghost small" disabled>PNG</button><button type="button" id="ex-svg" class="button ghost small" disabled>SVG</button><button type="button" id="ex-csv" class="button ghost small" disabled>CSV</button></div></div><div id="ex-status" class="explorer-status" role="status" aria-live="polite">Select a saved snapshot.</div><div id="ex-chart" class="explorer-chart"></div><p id="ex-map-legend" class="explorer-caption"></p><p id="ex-pixel" class="explorer-caption mono"></p><div class="explorer-quality"><strong id="ex-quality"></strong><details><summary>Quality, sampling and source</summary><pre id="ex-quality-detail"></pre><pre id="ex-provenance"></pre></details></div></section>
      <section class="panel explorer-table-panel"><div class="panel-heading"><h2>Rows</h2><div class="form-actions"><button type="button" id="ex-table-prev" class="button ghost small" disabled>Previous</button><button type="button" id="ex-table-next" class="button ghost small" disabled>Next</button></div></div><p id="ex-table-caption" class="explorer-caption"></p><div class="table-wrap"><table id="ex-table"></table></div><label class="check-label explorer-csv-setting"><input id="ex-csv-safe" type="checkbox" checked>CSV spreadsheet safety · prefix formula-like text</label></section></section></div>`;
    const view={root,q:selector=>root.querySelector(selector),api:options.api||api,generation:0,renderVersion:0,abort:new AbortController(),datasets:options.datasets||[],collections:[],fields:[],rows:[],mappings:{},page:0,raw:undefined,imageURLs:[],busy:false,compact:options.compact===true,onRendered:options.onRendered,onError:options.onError};active=view;applyOptions(view,{});
    if(view.compact){root.classList.toggle('explorer--compact',true);root.setAttribute('aria-label','Saved plot preview');view.q('.page-heading').hidden=true;view.q('.explorer-datasets').parentElement.hidden=true;view.q('.explorer-controls').hidden=true;view.q('.explorer-table-panel').hidden=true;view.q('#ex-save').hidden=true;view.q('#ex-save').disabled=true;status(view,'Loading saved plot…');}
    const fillDatasets=()=>{const search=view.q('#ex-search').value.toLowerCase(),selected=view.q('#ex-dataset').value;view.q('#ex-dataset').replaceChildren();option(view.q('#ex-dataset'),'','Choose a saved snapshot');view.datasets.filter(d=>!search||[d.name,d.source_id,d.id].join(' ').toLowerCase().includes(search)).forEach(d=>option(view.q('#ex-dataset'),d.id,(d.simulated?'SIMULATED · ':'')+(d.name||d.source_id)+' · '+d.count.toLocaleString()+' rows · '+(d.fetched_at||'unknown')));if(view.datasets.some(d=>d.id===selected))view.q('#ex-dataset').value=selected;};fillDatasets();
    view.q('#ex-search').addEventListener('input',fillDatasets);view.q('#ex-dataset').addEventListener('change',()=>{const id=view.q('#ex-dataset').value;if(id)loadDataset(view,id);});view.q('#ex-collection').addEventListener('change',()=>collectionChanged(view));view.q('#ex-type').addEventListener('change',()=>chartFields(view));root.querySelectorAll('[data-option]').forEach(node=>node.addEventListener('change',()=>markDirty(view)));
    view.q('#ex-raw').addEventListener('click',async()=>{try{if(!view.snapshot)throw Error('Select a saved snapshot first.');await loadRaw(view);}catch(error){status(view,error.message,true);}});view.q('#ex-render').addEventListener('click',()=>render(view));
    for(const [id,direction] of [['ex-table-prev',-1],['ex-table-next',1]])view.q('#'+id).addEventListener('click',()=>{view.page=Math.max(0,view.page+direction);renderTable(view,view.tableRows);});
    view.q('#ex-spec').addEventListener('click',()=>{try{const spec=getSpec(view);download(JSON.stringify(spec,null,2)+'\n','QuantLab2-plot.json','application/json');}catch(error){status(view,error.message,true);}});
    view.q('#ex-csv').addEventListener('click',()=>{if(!view.result||view.dirty)return;download(csv(view.result.rows,view.outputFields||view.fields,{spreadsheetSafe:view.q('#ex-csv-safe').checked}),'QuantLab2-'+view.spec.dataset_id.slice(0,8)+'.csv','text/csv;charset=utf-8');status(view,'CSV exported for '+view.result.rows.length.toLocaleString()+' plotted rows.');});
    view.q('#ex-png').addEventListener('click',()=>exportImage(view,'png'));view.q('#ex-svg').addEventListener('click',()=>exportImage(view,'svg'));
    view.q('#ex-save').addEventListener('click',async()=>{if(view.compact||view.busy||view.dirty||!view.spec)return;const generation=view.generation,version=view.renderVersion;view.busy=true;setBusy(view,true);try{const receipt=await view.api('/api/plots',{name:view.spec.options.title||TYPES[view.spec.type].name,spec:view.spec});if(!current(view)||generation!==view.generation||version!==view.renderVersion)return;view.savedReceipt=receipt;await savedChoices(view);if(!current(view)||generation!==view.generation||version!==view.renderVersion)return;view.q('#ex-saved').value=receipt.id;status(view,'Plot saved · '+receipt.id+'.');}catch(error){if(generation===view.generation)status(view,error.message,true);}finally{if(current(view)&&generation===view.generation){view.busy=false;setBusy(view,view.loading);}}});
    view.q('#ex-saved').addEventListener('change',async()=>{const id=view.q('#ex-saved').value;if(!id)return;const generation=++view.generation;try{const receipt=await view.api('/api/plots/'+encodeURIComponent(id));if(!current(view)||generation!==view.generation)return;await loadDataset(view,receipt.spec.dataset_id,receipt.spec);view.savedReceipt=receipt;}catch(error){if(generation===view.generation)status(view,error.message,true);}});
    view.q('#ex-spec-file').addEventListener('change',async event=>{const file=event.target.files[0],generation=view.generation,operation=(view.specRead||0)+1;view.specRead=operation;try{if(!file)return;if(file.size>65536)throw Error('Plot JSON is limited to 64 KiB.');const spec=validateSpec(JSON.parse(await file.text()));if(!current(view)||generation!==view.generation||operation!==view.specRead)return;if(!view.datasets.some(d=>d.id===spec.dataset_id))throw Error('The referenced dataset is not in this workspace.');await loadDataset(view,spec.dataset_id,spec);}catch(error){if(generation===view.generation&&operation===view.specRead)status(view,error.message,true);}finally{if(operation===view.specRead)event.target.value='';}});
    view.observer=new MutationObserver(()=>{if(view.plot&&current(view))window.Plotly?.relayout(view.plot,theme());});view.observer.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    if(view.compact&&typeof ResizeObserver!=='undefined'){
      view.resizeObserver=new ResizeObserver(entries=>{if(!current(view))return;const box=entries[0]?.contentRect;if(!box||box.width<=0||box.height<=0||view.resizeWidth===box.width&&view.resizeHeight===box.height)return;view.resizeWidth=box.width;view.resizeHeight=box.height;
        try{if(view.mapReady)view.map?.resize();if(view.plot&&window.Plotly?.Plots?.resize){const plot=view.plot;window.Plotly.Plots.resize(plot)?.catch(error=>{if(current(view)&&view.plot===plot)status(view,'Preview resize: '+error.message,true);});}}catch(error){status(view,'Preview resize: '+error.message,true);}
      });view.resizeObserver.observe(view.q('#ex-chart'));
    }
    if(!view.compact){savedChoices(view);const request=openRequest;openRequest=null;const spec=request?.spec||remembered,id=request?.dataset_id||spec?.dataset_id||view.datasets[0]?.id;if(id&&view.datasets.some(d=>d.id===id))loadDataset(view,id,spec&&spec.dataset_id===id?spec:undefined);else if(!view.datasets.length)status(view,'No saved snapshots. Fetch or import data in Sources.');}return view;
  }
  async function open(dataset_id,spec){openRequest={dataset_id,spec};if(active&&current(active)){openRequest=null;return loadDataset(active,dataset_id,spec);}return window.QuantLabApp?.navigate('explorer');}
  async function openPlot(id){const operation=++externalOperation,receipt=await api('/api/plots/'+encodeURIComponent(id));if(operation!==externalOperation)return false;return open(receipt.spec.dataset_id,receipt.spec);}
  window.QuantLabExplorer={mount,open,openPlot,dispose,versions:VERSIONS,testing:{readPath,numeric,normalizeRetainedRaw,dateValue,discoverCollections,discoverFields,sampleRows,compatibility,validateSpec,geometryOK,csv,buildPlot,trackFeatures,imageDimensions,boundedDimensions,assetBytes,projectionDefinition,projectCoordinates,rasterTransform,rgbPixels,blobFromURL,TYPES}};
})();
