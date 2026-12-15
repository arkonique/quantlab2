import React,{useRef} from 'react';
import {isScalarComparison,isStrategyTesting} from './strategy-testing.js';
import {StrategyTestingWidgets} from './strategy-testing.jsx';

const SLIDER_SPECS={
 period:{min:2,max:252,step:1},
 fast:{min:2,max:100,step:1},
 slow:{min:5,max:250,step:1},
 signal:{min:2,max:50,step:1},
 std_mult:{min:0.5,max:5,step:0.1},
 nbdev:{min:0.5,max:5,step:0.1},
 mult:{min:0.5,max:10,step:0.1},
 window:{min:2,max:252,step:1},
 lag:{min:0,max:60,step:1},
 periods:{min:1,max:60,step:1},
 alpha:{min:0.001,max:10,step:0.01},
 l1_ratio:{min:0,max:1,step:0.05},
 confidence:{min:0.05,max:0.99,step:0.01},
 n_estimators:{min:10,max:500,step:10},
 max_depth:{min:1,max:20,step:1},
 learning_rate:{min:0.01,max:0.5,step:0.01},
 C:{min:0.05,max:20,step:0.05},
 epsilon:{min:0.01,max:2,step:0.01},
 hidden_units:{min:4,max:256,step:4},
 max_iter:{min:50,max:1000,step:25},
 n_neighbors:{min:1,max:50,step:1},
 n_clusters:{min:2,max:20,step:1},
 n_components:{min:1,max:15,step:1},
 contamination:{min:0.01,max:0.3,step:0.01},
 nlags:{min:2,max:60,step:1},
 max_lag:{min:1,max:12,step:1},
 p:{min:0,max:12,step:1},
 d:{min:0,max:2,step:1},
 q:{min:0,max:6,step:1},
 P:{min:0,max:2,step:1},
 D:{min:0,max:2,step:1},
 Q:{min:0,max:2,step:1},
 seasonal_period:{min:2,max:366,step:1},
 horizon:{min:1,max:252,step:1},
 n_boot:{min:100,max:5000,step:100},
 test_size:{min:0.05,max:0.5,step:0.05},
 limit:{min:5,max:5000,step:5},
 max_iterations:{min:1,max:500,step:1},
 threshold:{min:-100,max:100,step:0.05},
 upper_threshold:{min:-100,max:100,step:0.05},
 bullish_threshold:{min:-10,max:10,step:0.01},
 bearish_threshold:{min:-10,max:10,step:0.01},
 decimals:{min:0,max:6,step:1},
 threshold1:{min:0,max:255,step:5},
 threshold2:{min:0,max:255,step:5},
 min_area:{min:5,max:500,step:5},
 ksize:{min:3,max:21,step:2},
 iterations:{min:1,max:10,step:1},
 max_keypoints:{min:50,max:2000,step:50},
 n_topics:{min:2,max:20,step:1},
 top_words:{min:2,max:20,step:1},
 max_features:{min:20,max:1000,step:20},
 top_k:{min:1,max:30,step:1},
 max_sentences:{min:1,max:15,step:1},
 hac_lags:{min:0,max:24,step:1},
 ma_window:{min:2,max:60,step:1},
 min_periods:{min:1,max:60,step:1},
};

const SELECT_OPTIONS={
 operator:['gt','gte','lt','lte','eq','neq','between','outside','add','sub','mul','div'],
 direction:['higher_is_bullish','lower_is_bullish'],
 compare_op:['gt','gte','lt','lte','eq','neq'],
 arith_op:['add','sub','mul','div','pow','mod'],
 method:['zscore','minmax','robust','pearson','spearman','kendall','mean','median','std','sum'],
 rule:['sign','bands','above'],
 strategy:['mean','median','zero','ffill'],
 agg:['mean','sum','min','max','count','std','median'],
 how:['inner','left','right','outer'],
 mode:['pct_change','diff','lag','clahe','blur','sharpen','grayscale','open','close','erode','dilate','otsu','kmeans'],
 kernel:['rbf','linear','poly','sigmoid'],
 backend:['salient_regions','hog_people','haar_face','onnx_yolo'],
 function:['log','exp','sqrt','abs','zscore','pct_change','diff','rolling_mean','rolling_std'],
 task:['regression','classification'],
 severity:['info','warning','critical'],
 label_format:['coco','yolo'],
 index:['ndvi','ndwi','evi','savi'],
};

const DATA_TYPES=[
 ['number','Float'],
 ['integer','Int'],
 ['boolean','Bool'],
 ['string','Text'],
 ['series','Series'],
 ['table','Table / CSV'],
 ['json','JSON Object'],
 ['image','Image File'],
];

const TYPE_DEFAULTS={
 number:10.0,
 integer:20,
 boolean:true,
 string:'hello',
 series:[100.0,101.4,100.8,102.9,104.2,103.5,106.1],
 table:[{date:'2025-01-01',value:100.0},{date:'2025-01-02',value:101.5},{date:'2025-01-03',value:100.9},{date:'2025-01-04',value:103.2}],
 json:{label:'variable',value:1.0},
 image:'',
};

function stop(e){e.stopPropagation();}

function SliderRow({label,value,spec,onChange}){
 const num=typeof value==='number'&&Number.isFinite(value)?value:Number(value)||0;
 const min=Math.min(spec.min,num),max=Math.max(spec.max,num);
 return <div className="wf-w-row">
  <div className="wf-w-head">
   <span className="wf-w-lbl">{label}</span>
   <input className="wf-w-num" type="number" step={spec.step} value={num} onChange={e=>{const n=Number(e.target.value);if(Number.isFinite(n))onChange(n);}}/>
  </div>
  <input className="wf-w-range" type="range" min={min} max={max} step={spec.step} value={num} onChange={e=>onChange(Number(e.target.value))}/>
 </div>;
}

function DataValueWidget({request,isWired,onChange}){
 const fileRef=useRef(null);
 const dtype=request.data_type||'number';
 const literal=request.literal!==undefined?request.literal:TYPE_DEFAULTS[dtype];

 function handleTypeChange(nextType){
  onChange(['data_type'],nextType);
  onChange(['literal'],TYPE_DEFAULTS[nextType]);
  onChange(['file_path'],'');
  onChange(['data_uri'],'');
 }

 function handleFile(file){
  if(!file)return;
  if(dtype==='image'){
   const reader=new FileReader();
   reader.onload=()=>{
    onChange(['data_uri'],String(reader.result||''));
    onChange(['literal'],file.name);
   };
   reader.readAsDataURL(file);
  } else {
   file.text().then(text=>{
    onChange(['inline_text'],text.slice(0,250000));
    onChange(['literal'],file.name);
   }).catch(()=>{});
  }
 }

 return <div className="wf-node-widgets nodrag nowheel" onMouseDown={stop}>
  <div className="wf-w-row">
   <div className="wf-w-head">
    <span className="wf-w-lbl">Type</span>
    <select className="wf-w-select" aria-label="Data type" value={dtype} onChange={e=>handleTypeChange(e.target.value)}>
     {DATA_TYPES.map(([k,lbl])=><option key={k} value={k}>{lbl}</option>)}
    </select>
   </div>
  </div>
  {isWired?<div className="wf-w-wired">Driven by input wire ({dtype})</div>:
   dtype==='number'?<SliderRow label="Value" value={Number(literal)||0} spec={{min:-100,max:100,step:0.1}} onChange={v=>onChange(['literal'],v)}/>:
   dtype==='integer'?<SliderRow label="Value" value={Math.round(Number(literal)||0)} spec={{min:0,max:200,step:1}} onChange={v=>onChange(['literal'],Math.round(v))}/>:
   dtype==='boolean'?<label className="wf-w-check"><input type="checkbox" checked={Boolean(literal)} onChange={e=>onChange(['literal'],e.target.checked)}/><span>{Boolean(literal)?'True':'False'}</span></label>:
   dtype==='string'?<div className="wf-w-row"><span className="wf-w-lbl">Text</span><input className="wf-w-text" value={String(literal??'')} placeholder="Enter text…" onChange={e=>onChange(['literal'],e.target.value)}/></div>:
   dtype==='series'?<div className="wf-w-row"><span className="wf-w-lbl">Numbers (comma-separated)</span><input className="wf-w-text" value={Array.isArray(literal)?literal.join(', '):String(literal??'')} placeholder="100, 102.5, 101.8" onChange={e=>onChange(['literal'],e.target.value)}/></div>:
   dtype==='table'?<div className="wf-w-row">
    <div className="wf-w-head"><span className="wf-w-lbl">CSV / JSON or File</span><button type="button" className="wf-w-file-btn" onClick={()=>fileRef.current?.click()}>Load file…</button></div>
    <input ref={fileRef} type="file" hidden accept=".csv,.json,.txt" onChange={e=>handleFile(e.target.files?.[0])}/>
    <textarea className="wf-w-area" rows={3} placeholder="date,value&#10;2025-01-01,100" value={typeof request.inline_text==='string'&&request.inline_text?request.inline_text:(typeof literal==='string'?literal:JSON.stringify(literal))} onChange={e=>onChange(['inline_text'],e.target.value)}/>
   </div>:
   dtype==='image'?<div className="wf-w-row">
    <div className="wf-w-head"><span className="wf-w-lbl">Image</span><button type="button" className="wf-w-file-btn" onClick={()=>fileRef.current?.click()}>Select image…</button></div>
    <input ref={fileRef} type="file" hidden accept="image/*" onChange={e=>handleFile(e.target.files?.[0])}/>
    <input className="wf-w-text" placeholder="Or local image path…" value={request.file_path||''} onChange={e=>onChange(['file_path'],e.target.value)}/>
    {request.data_uri&&<img className="wf-w-thumb" src={request.data_uri} alt="Selected preview"/>}
   </div>:
   <div className="wf-w-row"><span className="wf-w-lbl">JSON</span><textarea className="wf-w-area" rows={2} value={typeof literal==='string'?literal:JSON.stringify(literal)} onChange={e=>onChange(['literal'],e.target.value)}/></div>
  }
 </div>;
}

export function NodeWidgets({operation,request,connectedPorts,onChange}){
 if(!request||operation==='display'||operation==='dataset'||operation==='custom_node'||operation==='fetch'||operation==='publish'||operation==='document'||operation==='text_features'||operation==='raster_features'||operation==='script')return null;
 if(operation==='data_value'){
  return <DataValueWidget request={request} isWired={Boolean(connectedPorts?.has('value'))} onChange={onChange}/>;
 }
 if(operation==='stats'&&isStrategyTesting(request)||operation==='logic'&&isScalarComparison(request))return <StrategyTestingWidgets request={request} connectedPorts={connectedPorts} onChange={onChange}/>;

 if(operation==='plot'){
  const spec=request.spec||{};
  const saveDisk=Boolean(spec.options?.save_to_disk);
  return <div className="wf-node-widgets nodrag nowheel" onMouseDown={stop}>
   <div className="wf-w-row">
    <div className="wf-w-head">
     <span className="wf-w-lbl">Chart</span>
     <select className="wf-w-select" value={spec.type||'table'} onChange={e=>onChange(['spec','type'],e.target.value)}>
      {['table','line','area','bar','scatter','bubble','histogram','box','violin','heatmap','candlestick','ohlc','pie','donut','map','scatter3d','surface'].map(t=><option key={t} value={t}>{t}</option>)}
     </select>
    </div>
   </div>
   <label className="wf-w-check"><input type="checkbox" checked={saveDisk} onChange={e=>onChange(['spec','options','save_to_disk'],e.target.checked)}/><span>Save to user folder</span></label>
  </div>;
 }

 // Collect primary editable params cleanly across indicator, stats, ml, vision, nlp, logic, control, data_op, listener_action, prepare, model
 let basePath=['params'];
 let params=request.params;
 if(operation==='prepare'&&Array.isArray(request.operations)&&request.operations[0]){
  basePath=['operations',0];
  params=request.operations[0];
 }
 if(!params||typeof params!=='object')return null;

 const entries=Object.entries(params).filter(([k,v])=>{
  if(['op','algorithm','test','dataset_id','red_dataset_id','nir_dataset_id','scl_dataset_id','model_path','image_path','image_a','image_b','drop_columns','group_by','assertion','fields','cases','keys'].includes(k))return false;
  return typeof v==='number'||typeof v==='boolean'||typeof v==='string';
 }).slice(0,5);

 if(!entries.length)return null;

 return <div className="wf-node-widgets nodrag nowheel" onMouseDown={stop}>
  {entries.map(([key,val])=>{
   const path=[...basePath,key];
   const label=key.replace(/_/g,' ');
   if(typeof val==='boolean'){
    return <label key={key} className="wf-w-check"><input type="checkbox" checked={val} onChange={e=>onChange(path,e.target.checked)}/><span>{label}</span></label>;
   }
   if(typeof val==='number'){
    const portKey=path.join('.');
    if(connectedPorts?.has(portKey)){
     return <div key={key} className="wf-w-row"><div className="wf-w-head"><span className="wf-w-lbl">{label}</span><span className="wf-w-wired-mini">Wired</span></div></div>;
    }
    const spec=SLIDER_SPECS[key]||{min:val<0?val*2:-100,max:val>0?Math.max(val*3,10):100,step:Number.isInteger(val)?1:0.05};
    return <SliderRow key={key} label={label} value={val} spec={spec} onChange={v=>onChange(path,v)}/>;
   }
   if(typeof val==='string'){
    const opts=key==='operator'?((request.op==='arithmetic'||request.op==='column_math')?SELECT_OPTIONS.arith_op:SELECT_OPTIONS.compare_op):SELECT_OPTIONS[key];
    if(opts&&opts.includes(val)){
     return <div key={key} className="wf-w-row"><div className="wf-w-head"><span className="wf-w-lbl">{label}</span><select className="wf-w-select" value={val} onChange={e=>onChange(path,e.target.value)}>{opts.map(o=><option key={o} value={o}>{o}</option>)}</select></div></div>;
    }
    return <div key={key} className="wf-w-row"><div className="wf-w-head"><span className="wf-w-lbl">{label}</span><input className="wf-w-text wf-w-inline-input" value={val} placeholder={label} onChange={e=>onChange(path,e.target.value)}/></div></div>;
   }
   return null;
  })}
 </div>;
}
