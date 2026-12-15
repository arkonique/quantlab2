import {customInputPorts,customOutputPorts} from './custom-nodes.js';
import {portMeta} from './model.js';
import {isScalarComparison,isStrategyTesting,STRATEGY_NUMERIC_PARAMS,strategyInputDescriptors,strategyOutputDescriptors} from './strategy-testing.js';

const title=value=>String(value).replace(/_/g,' ').replace(/\b\w/g,letter=>letter.toUpperCase());
export const portName=port=>({
 dataset:'Table',dataset_id:'Table',table:'Table',table_b:'Right Table',plot_data:'Table',
 series:'Series',series_b:'Series B',secondary:'Secondary',ohlcv:'OHLCV',
 a:'A',b:'B',condition:'Condition',bullish_condition:'Bullish If',bearish_condition:'Bearish If',if_true:'If True',if_false:'If False',
 value:'Value',selector:'Selector',items:'Items',model:'Model',
 y_true:'Actual',y_pred:'Predicted',image:'Image',image_b:'Image B',
 band_a:'Band A',band_b:'Band B',documents:'Documents',text:'Text',
 script_id:'Run',experiment_id:'Model',result:'Result',signal:'Signal',classification:'State',
 boolean:'Bool',triggered:'Triggered',output:'Output',outputs:'Outputs',
 train:'Train',test:'Test',detections:'Detections',predictions:'Predictions',
 plot_id:'Plot',plot:'Plot',preview_id:'Preview',preview_hash:'Preview hash',
 input:'Input',display:'Display'
}[port]||port.replace(/^params\./,'').replace(/^research_selection\./,'').replace(/_/g,' '));

export function inputPorts(node,caps,advanced=false){
 const output=[],add=(port,type='table',label)=>{
  if(!output.some(p=>p.port===port))output.push({port,type,label:label||portName(port),meta:portMeta(type)});
 },r=node.request||{};

 if(node.operation==='dataset')return output;
 if(node.operation==='custom_node'){
  return customInputPorts(r).concat(
   (r.dataset_ids||[]).map((_,index)=>({port:'dataset_ids.'+index,type:'dataset_id',label:'Table '+(index+1)})),
   (r.asset_selections||[]).map((_,index)=>({port:'asset_selections.'+index+'.dataset_id',type:'dataset_id',label:'File '+(index+1)}))
  ).map(p=>({...p,meta:portMeta(p.type)}));
 }
 if(['prepare','document','signal_listener'].includes(node.operation))add('dataset_id','dataset_id');
 if(node.operation==='prepare')r.operations?.forEach((op,i)=>{if(['asof_join','observation_join'].includes(op.op))add(`operations.${i}.dataset_id`,'dataset_id',op.op==='observation_join'?'Right table':'Feature table');});
 if(node.operation==='text_features'&&r.action!=='publish')(r.dataset_ids?.length?r.dataset_ids:[null]).forEach((_,i)=>add(`dataset_ids.${i}`,'dataset_id','Text '+(i+1)));
 if(node.operation==='raster_features'){if(r.params?.operation==='ndvi'){add('params.red_dataset_id','dataset_id','Red · B04');add('params.nir_dataset_id','dataset_id','NIR · B08');add('params.scl_dataset_id','dataset_id','SCL');}else add('params.dataset_id','dataset_id');}
 if(node.operation==='plot')add('plot_data','table','Table');
 if(node.operation==='script'){(r.dataset_ids?.length?r.dataset_ids:[null]).forEach((_,i)=>add(`dataset_ids.${i}`,'dataset_id','Table '+(i+1)));r.asset_selections?.forEach((_,i)=>add(`asset_selections.${i}.dataset_id`,'dataset_id','File '+(i+1)));}
 if(node.operation==='publish'){add('script_id','script_id');add('artifact_id','artifact_id');}
 if(node.operation==='model'){
  if(r.research_selection)add('research_selection.dataset_id','dataset_id');else if(Object.hasOwn(r,'dataset_id'))add('dataset_id','dataset_id');
  for(const key of ['surface_fit_id','rate_curve_fit_id'])if(Object.hasOwn(r,key))add(key,'experiment_id',title(key));
  if(advanced)for(const key of Object.keys(r.params||{}))add('params.'+key,'json',title(key));
 }
 if(advanced&&node.operation==='fetch')for(const key of Object.keys(r.params||{}))add('params.'+key,'json',title(key));

 // New typed workbench operations
 if(node.operation==='logic'){
  const op=String(r.op||'compare').toLowerCase();
  if(op==='constant')return output;
  if(op==='scalar_compare'){add('a','number','Value A');add('b','number','Value B (optional)');}
  else if(op==='series_extract'||op==='ohlcv_extract')add('table','table','Table');
  else if(op==='series_combine'){add('a','series','Series A');add('b','series','Series B');}
  else if(['not','any','all'].includes(op))add('a','boolean','Bool');
  else if(['and','or','xor','nand','boolean'].includes(op)){add('a','boolean','A');add('b','boolean','B');}
  else if(op==='math_transform')add('a','series','Series');
  else {add('a','series','A');add('b','series','B');}
 }
 if(node.operation==='control'){
  const op=String(r.op||'if_else').toLowerCase();
  if(op==='if_else'){add('condition','boolean','Condition');add('if_true','any','If True');add('if_false','any','If False');}
  else if(op==='gate'){add('condition','boolean','Condition');add('value','any','Value');}
  else if(op==='switch'){add('selector','any','Selector');add('a','any','Default');}
  else if(op==='for_each')add('items','array','Items');
  else if(op==='merge'){add('a','any','A');add('b','any','B');}
 }
 if(node.operation==='indicator'){
  const meta=caps?.indicators?.find(i=>i.id===String(r.indicator||'').toLowerCase());
  const inType=meta?.input_type==='ohlcv'?'ohlcv':'series';
  add('series',inType,inType==='ohlcv'?'OHLCV':'Series');
  if(meta?.input_type==='series_pair')add('secondary','series','Series B');
 }
 if(node.operation==='data_op'){
  add('table','table','Table');
  if(String(r.op||'')==='join')add('table_b','table','Right Table');
 }
 if(node.operation==='stats'){
  const op=String(r.op||'descriptive').toLowerCase();
  const testing=strategyInputDescriptors(r);
  if(testing)for(const port of testing)add(port.port,port.type,port.label);
  else if(['correlation','ols','regression','ridge'].includes(op))add('table','table','Table');
  else if(op==='granger'||(op==='hypothesis_test'&&!['ttest_1sample','anova_oneway','chi_square'].includes(r.params?.test))){
   add('series','series','Series X');add('series_b','series','Series Y');
  } else if(op==='hypothesis_test'&&['anova_oneway','chi_square'].includes(r.params?.test))add('table','table','Table');
  else add('series','series','Series');
 }
 if(node.operation==='ml'){
  const op=String(r.op||'train').toLowerCase();
  if(op==='predict'){add('model','model','Model');add('table','table','Features');}
  else if(op==='evaluate'){add('y_true','series','Actual');add('y_pred','series','Predicted');}
  else add('table','table','Table');
 }
 if(node.operation==='vision'){
  const op=String(r.op||'inspect').toLowerCase();
  if(op==='spectral_index'){add('band_a','series','Band A');add('band_b','series','Band B');}
  else if(op==='change_detect'){add('image','image','Image A');add('image_b','image','Image B');}
  else add('image','image','Image');
 }
 if(node.operation==='nlp'){
  add('table','table','Table');
  if(advanced)add('documents','string','Text');
 }
 if(node.operation==='listener_action'){
  const act=String(r.action||'notify').toLowerCase();
  if(act==='threshold_trigger')add('value','series','Series / Value');
  else if(act==='metric_notify'){add('value','any','Metric / Series');add('condition','boolean','Gate (Optional)');}
  else if(act==='signal_notify'){add('value','any','Score / Series');add('bullish_condition','boolean','Bullish If');add('bearish_condition','boolean','Bearish If');add('condition','boolean','Gate (Optional)');}
  else {add('condition','boolean','Condition');add('value','any','Payload');}
 }
 if(node.operation==='data_value'){
  const dt=r.data_type||r.params?.data_type||'number';
  add('value',dt,portMeta(dt).label);
 }
 if(node.operation==='display'){
  add('input','any','Viz / Data');
 }
 // Expose ComfyUI-style typed input ports for every numeric slider parameter on parameterized nodes
 const SLIDER_OPS=new Set(['indicator','stats','ml','vision','nlp','data_op','logic','control','listener_action']);
 const INT_PARAMS=new Set(['period','fast','slow','signal','window','lag','periods','n_estimators','max_depth','hidden_units','max_iter','n_neighbors','n_clusters','n_components','nlags','max_lag','p','d','q','P','D','Q','seasonal_period','horizon','n_boot','n_resamples','n_paths','block_length','limit','max_iterations','threshold1','threshold2','min_area','ksize','iterations','max_keypoints','n_topics','top_words','max_features','top_k','max_sentences','min_periods','hac_lags','ma_window','seed','decimals']);
 if(SLIDER_OPS.has(node.operation)&&r.params&&typeof r.params==='object'&&!(node.operation==='logic'&&String(r.op||'').toLowerCase()==='constant')){
  for(const [k,v]of Object.entries(r.params)){
   if(typeof v==='number'&&Number.isFinite(v)||(isStrategyTesting(r)||isScalarComparison(r))&&v==null&&STRATEGY_NUMERIC_PARAMS.has(k)){
    add('params.'+k,INT_PARAMS.has(k)?'integer':'number',title(k));
   }
  }
 }
 return output;
}

export function outputPorts(node,caps,advanced=false){
 const addMeta=p=>({...p,meta:portMeta(p.type)});
 if(node.operation==='custom_node'){
  const ports=customOutputPorts(node.request).map(addMeta);
  return advanced?ports:ports.filter(port=>port.port!=='result');
 }
 const r=node.request||{};
 if(node.operation==='logic'){
  const op=String(r.op||'compare').toLowerCase();
  if(op==='constant'){const dt=r.params?.data_type||'number';return [addMeta({port:'value',type:dt,label:portMeta(dt).label})];}
  if(op==='scalar_compare')return [addMeta({port:'boolean',type:'boolean',label:'Comparison'})];
  if(op==='ohlcv_extract')return [addMeta({port:'ohlcv',type:'ohlcv',label:'OHLCV'}),addMeta({port:'series',type:'series',label:'Close'})];
  if(op==='series_combine')return [addMeta({port:'table',type:'table',label:'Table'})];
  if(['crossover','crosses_above','crosses_below'].includes(op))return [addMeta({port:'boolean',type:'boolean',label:'Triggered'}),addMeta({port:'signal',type:'signal',label:'Signal'})];
  if(['compare','gt','gte','lt','lte','eq','neq','and','or','not','xor','nand','any','all','boolean'].includes(op))return [addMeta({port:'boolean',type:'boolean',label:'Bool'}),addMeta({port:'series',type:'series',label:'Mask'})];
  return [addMeta({port:'series',type:'series',label:'Series'})];
 }
 if(node.operation==='control'){
  const op=String(r.op||'if_else').toLowerCase();
  if(op==='for_each')return [addMeta({port:'items',type:'array',label:'Items'})];
  if(op==='while_loop')return [addMeta({port:'series',type:'series',label:'Trace'}),addMeta({port:'value',type:'number',label:'Final'})];
  return [addMeta({port:'output',type:'any',label:'Output'})];
 }
 if(node.operation==='indicator')return [addMeta({port:'series',type:'series',label:'Series'}),...(advanced?[addMeta({port:'outputs',type:'json',label:'All Bands'})]:[])];
 if(node.operation==='data_op'){
  if(String(r.op||'')==='train_test_split')return [addMeta({port:'train',type:'table',label:'Train'}),addMeta({port:'test',type:'table',label:'Test'})];
  return [addMeta({port:'table',type:'table',label:'Table'})];
 }
 if(node.operation==='stats'){
  const op=String(r.op||'').toLowerCase();
  const testing=strategyOutputDescriptors(r,advanced);if(testing)return testing.map(addMeta);
  if(op==='arima'||op==='sarima')return [addMeta({port:'result',type:'json',label:'Stats'}),addMeta({port:'forecast',type:'series',label:'Forecast'}),addMeta({port:'fitted',type:'series',label:'Fitted'})];
  return [addMeta({port:'result',type:'json',label:'Stats'}),...(advanced?[addMeta({port:'series',type:'series',label:'Series'})]:[])];
 }
 if(node.operation==='ml'){
  const op=String(r.op||'train').toLowerCase();
  if(op==='train')return [addMeta({port:'model',type:'model',label:'Model'}),addMeta({port:'predictions',type:'series',label:'Preds'})];
  if(op==='predict')return [addMeta({port:'series',type:'series',label:'Preds'})];
  return [addMeta({port:'result',type:'json',label:'Result'})];
 }
 if(node.operation==='vision')return [addMeta({port:'image',type:'image',label:'Image'}),addMeta({port:'detections',type:'array',label:'Detections'}),...(advanced?[addMeta({port:'result',type:'json',label:'Metadata'})]:[])];
 if(node.operation==='nlp')return [addMeta({port:'result',type:'json',label:'Result'})];
 if(node.operation==='listener_action')return [addMeta({port:'signal',type:'signal',label:'Signal'}),addMeta({port:'triggered',type:'boolean',label:'Triggered'})];
 if(node.operation==='data_value'){
  const dt=r.data_type||r.params?.data_type||'number';
  return [addMeta({port:'value',type:dt,label:portMeta(dt).label})];
 }
 if(node.operation==='display'){
  return [addMeta({port:'display',type:'plot',label:'Display'})];
 }

 const descriptors=caps.operations?.[node.operation]?.outputs||{};
 let ports=Object.entries(descriptors).map(([port,info])=>addMeta({port,...info,label:portName(port)}));
 if(node.operation==='text_features'&&r.action==='publish')ports=ports.filter(p=>!p.port.startsWith('preview_'));
 if(node.operation==='script')ports=ports.filter(p=>p.port!=='artifact_id:N').concat(addMeta({port:'artifact_id:0',type:'artifact_id',label:'Output 1'}));
 return advanced?ports:ports.filter(p=>['dataset','result','signal','experiment_id','script_id','artifact_id:0','plot_id'].includes(p.port));
}

export function nodePorts(node,graph,caps,advanced,output){
 const ports=output?outputPorts(node,caps,advanced):inputPorts(node,caps,advanced);
 for(const edge of graph.edges){
  const endpoint=output?edge.from:edge.to;
  if(endpoint.node!==node.id||ports.some(port=>port.port===endpoint.port))continue;
  const type=(output?caps.operations?.[node.operation]?.outputs?.[endpoint.port]?.type:null)||(endpoint.port.startsWith('artifact_id:')?'artifact_id':endpoint.port.endsWith('dataset_id')?'dataset_id':endpoint.port.endsWith('_fit_id')?'experiment_id':endpoint.port.endsWith('_hash')?'sha256':'json');
  ports.push({port:endpoint.port,type,label:portName(endpoint.port),meta:portMeta(type)});
 }
 return ports;
}
