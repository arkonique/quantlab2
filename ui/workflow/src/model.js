import {emptyHypothesisArray,hypothesisInputConflict,STRATEGY_TESTING_PRESETS,STRATEGY_LOGIC_PRESETS} from './strategy-testing.js';

export const SCHEMA='quantlab2.research-graph.v1';
export const MAX_NODES=100;
export const MAX_EDGES=500;
export const DATA_METHODS=new Set(['risk','performance','garch','backtest','walk_forward','stationarity','ou_model','kalman_filter','covariance_model','risk_model','portfolio','multi_asset_backtest','sabr_calibrate','heston_calibrate','ssvi_calibrate','convex_calibrate']);
export const RESEARCH_METHODS=new Set(['factor','factor_model','linear_prediction','nested_research','purged_cv','execution_backtest']);
export const RETROSPECTIVE_METHODS=new Set(['factor','factor_model','linear_prediction','nested_research']);

export const PORT_TYPES={
 table:{label:'Table',color:'#3B82F6',shape:'square'},
 dataset:{label:'Table',color:'#3B82F6',shape:'square'},
 dataset_id:{label:'Table',color:'#3B82F6',shape:'square'},
 series:{label:'Series',color:'#06B6D4',shape:'circle'},
 ohlcv:{label:'OHLCV',color:'#14B8A6',shape:'circle'},
 number:{label:'Float',color:'#10B981',shape:'circle'},
 integer:{label:'Int',color:'#84CC16',shape:'circle'},
 boolean:{label:'Bool',color:'#F59E0B',shape:'diamond'},
 string:{label:'Text',color:'#EC4899',shape:'circle'},
 array:{label:'Array',color:'#6366F1',shape:'square'},
 image:{label:'Image',color:'#A855F7',shape:'square'},
 model:{label:'Model',color:'#7C3AED',shape:'diamond'},
 experiment_id:{label:'Model',color:'#7C3AED',shape:'diamond'},
 plot:{label:'Plot',color:'#F43F5E',shape:'square'},
 plot_id:{label:'Plot',color:'#F43F5E',shape:'square'},
 signal:{label:'Signal',color:'#F97316',shape:'diamond'},
 script_id:{label:'Run',color:'#64748B',shape:'circle'},
 artifact_id:{label:'Artifact',color:'#64748B',shape:'circle'},
 preview_id:{label:'Preview',color:'#EC4899',shape:'circle'},
 sha256:{label:'Hash',color:'#94A3B8',shape:'circle'},
 json:{label:'Object',color:'#94A3B8',shape:'circle'},
 any:{label:'Any',color:'#CBD5E1',shape:'circle'}
};

export function portMeta(type){
 const k=normalizeType(type);
 return PORT_TYPES[k]||PORT_TYPES.json;
}

export function normalizeType(type){
 const v=String(type||'json').trim().toLowerCase();
 if(v==='float'||v==='double')return 'number';
 if(v==='int')return 'integer';
 if(v==='bool')return 'boolean';
 if(v==='str'||v==='text')return 'string';
 if(v==='plot_data')return 'table';
 if(v==='object'||v==='dict')return 'json';
 return PORT_TYPES[v]?v:'json';
}

const TABLE_TYPES=new Set(['table','dataset','dataset_id']);
const SERIES_TYPES=new Set(['series','ohlcv']);

export function compatible(from,to){
 if(!from||!to)return false;
 const src=normalizeType(from.type||from),dst=normalizeType(to.type||to);
 if(src===dst)return true;
 if(dst==='any'||dst==='value')return true;
 if(src==='plot'||src==='plot_id'||dst==='plot'||dst==='plot_id'){
  return (src==='plot'||src==='plot_id')&&(dst==='plot'||dst==='plot_id');
 }
 if(dst==='image'||src==='image'){
  return (src==='image'&&dst==='image')||(src==='image'&&TABLE_TYPES.has(dst))||(TABLE_TYPES.has(src)&&dst==='image');
 }
 if(dst==='model'||dst==='experiment_id'||src==='model'||src==='experiment_id'){
  return (src==='model'||src==='experiment_id')&&(dst==='model'||dst==='experiment_id');
 }
 if(TABLE_TYPES.has(src)&&TABLE_TYPES.has(dst))return true;
 if(src==='ohlcv'&&dst==='series')return true;
 if(SERIES_TYPES.has(src)&&TABLE_TYPES.has(dst))return true;
 if(src==='integer'&&dst==='number')return true;
 if((src==='boolean'&&dst==='signal')||(src==='signal'&&dst==='boolean'))return true;
 if(dst==='json')return ['json','number','integer','boolean','string','array','signal','series'].includes(src);
 return false;
}

const unsafe=new Set(['__proto__','prototype','constructor']);
export function clone(value){return value===undefined?undefined:structuredClone(value);}
export function emptyGraph(name='Untitled research'){return {schema:SCHEMA,name,hypothesis:'',project_id:null,nodes:[],edges:[],layout:{nodes:{},viewport:{x:0,y:0,zoom:1}}};}
export function pathParts(path){const values=Array.isArray(path)?path:String(path).split('.');if(!values.length||values.some(p=>!['string','number'].includes(typeof p)||String(p)===''||unsafe.has(String(p))))throw Error('Invalid field path.');return values;}
export function getAtPath(value,path){for(const part of pathParts(path)){if(value==null)return undefined;value=value[part];}return value;}
export function setAtPath(value,path,next){const parts=pathParts(path),result=clone(value??{});let current=result;for(let i=0;i<parts.length-1;i++){const key=parts[i],following=parts[i+1];if(current[key]==null)current[key]=/^\d+$/.test(String(following))?[]:{};if(typeof current[key]!=='object')throw Error('A parent field is a scalar.');current=current[key];}current[parts.at(-1)]=clone(next);return result;}
export function parseScalar(type,raw){if(type==='boolean'){if(typeof raw!=='boolean')throw Error('Choose a boolean value.');return raw;}if(type==='number'||type==='integer'){if(raw===null||typeof raw==='string'&&!raw.trim())return null;const number=typeof raw==='number'?raw:Number(String(raw).trim());if(typeof raw==='boolean'||!Number.isFinite(number)||(type==='integer'&&!Number.isInteger(number)))throw Error('Enter a finite '+type+'.');return number;}return raw==null?'':String(raw);}
export function formType(value){return value===null?'null':Array.isArray(value)?'array':typeof value;}
export function finiteDocument(value,maxBytes=4*1024*1024){const seen=new Set();function walk(item,depth){if(depth>40)throw Error('Document is too deeply nested.');if(['undefined','function','symbol','bigint'].includes(typeof item))throw Error('Document must contain JSON values.');if(typeof item==='number'&&!Number.isFinite(item))throw Error('Numbers must be finite.');if(item&&typeof item==='object'){if(seen.has(item))throw Error('Document cannot contain cycles.');seen.add(item);for(const [key,child]of Object.entries(item)){if(unsafe.has(key))throw Error('Unsupported field name.');walk(child,depth+1);}seen.delete(item);}}walk(value,0);const text=JSON.stringify(value);if(new TextEncoder().encode(text).length>maxBytes)throw Error('Document exceeds its size limit.');return text;}
export function enableResearchBinding(request){const result=clone(request);if(!RESEARCH_METHODS.has(result.method))throw Error('This model uses its own explicit input contract.');const fields={factor:['x','y'],factor_model:['factors','y'],linear_prediction:['factors','y'],nested_research:['features','targets','label_end','feature_available_indices'],purged_cv:['label_start','label_end'],execution_backtest:['prices','volumes','target_weights','availability_indices','split_ratios','dividends','tradable','quote_age']}[result.method];result.params={...(result.params||{})};for(const field of fields)delete result.params[field];delete result.dataset_id;result.research_selection={...(result.research_selection||{}),dataset_id:null};return result;}
export function researchModeSelection(request,mode){if(!RETROSPECTIVE_METHODS.has(request.method)||!['strict','retrospective'].includes(mode))throw Error('Choose an analysis mode supported by this method.');const selection=clone(request.research_selection||{});selection.analysis_mode=mode;if(mode==='retrospective')delete selection.as_of;return selection;}
export function hasReviewedPublication(request){return request?.action==='publish'&&/^[0-9a-f]{32}$/.test(request.preview_id||'')&&/^[0-9a-f]{64}$/.test(request.preview_hash||'');}
export function isConnected(graph,nodeId,port){return graph.edges.some(e=>e.to.node===nodeId&&e.to.port===port);}
const SLIDER_PARAM_OPS=new Set(['indicator','stats','ml','vision','nlp','data_op','logic','control','listener_action']);
export function addEdge(graph,connection,types={}){const from={node:connection.source??connection.from?.node,port:connection.sourceHandle??connection.from?.port},to={node:connection.target??connection.to?.node,port:connection.targetHandle??connection.to?.port};if(!from.node||!to.node||!from.port||!to.port||from.node===to.node)throw Error('Connect different nodes using compatible ports.');const source=graph.nodes.find(n=>n.id===from.node),target=graph.nodes.find(n=>n.id===to.node);if(!source||!target)throw Error('Connection node is missing.');if(types.from&&types.to&&!compatible(types.from,types.to)){const a=portMeta(types.from.type||types.from).label,b=portMeta(types.to.type||types.to).label;throw Error(`Type mismatch: ${a} cannot connect to ${b}.`);}const bound=port=>port==='plot_data'?['spec.dataset_id','spec.records_hash','spec.raw_hash']:[port];if(graph.edges.some(e=>e.to.node===to.node&&(bound(e.to.port).some(path=>bound(to.port).includes(path))||hypothesisInputConflict(target,e.to.port,to.port))))throw Error('This input already has a connection.');if(connection.from?.path){const extra=connection.from.path;if(!Array.isArray(extra)||extra.length>16||extra.length&&!((source.operation==='model'&&from.port==='result')||(source.operation==='custom_node'&&(from.port==='result'||from.port.startsWith('outputs.')))))throw Error('Only a JSON result accepts a bounded extra path.');for(const part of extra)if(!(Number.isInteger(part)&&part>=0&&part<=200000)&&!(typeof part==='string'&&/^(?:[A-Za-z_][A-Za-z0-9_]*|0|[1-9][0-9]{0,5})$/.test(part)&&!unsafe.has(part)))throw Error('Invalid result path component.');from.path=clone(extra);}if(target.operation==='text_features'&&target.request?.action==='publish')throw Error('Publication must use a preview you explicitly reviewed.');const paths=to.port==='plot_data'?['spec.dataset_id','spec.records_hash','spec.raw_hash']:[to.port];const allowParamOverride=SLIDER_PARAM_OPS.has(target.operation)&&to.port.startsWith('params.');if(!allowParamOverride&&paths.some(path=>getAtPath(target.request,path)!=null&&!emptyHypothesisArray(target,path)))throw Error('Clear the literal value before connecting this input.');const next={...clone(graph),edges:[...clone(graph.edges),{from,to}]};const visiting=new Set(),visited=new Set();function visit(id){if(visiting.has(id))throw Error('Connections cannot create a cycle.');if(visited.has(id))return;visiting.add(id);for(const edge of next.edges.filter(e=>e.from.node===id))visit(edge.to.node);visiting.delete(id);visited.add(id);}for(const node of next.nodes)visit(node.id);return next;}
export function validateGraphDocument(graph){finiteDocument(graph);if(!graph||graph.schema!==SCHEMA||!Array.isArray(graph.nodes)||!Array.isArray(graph.edges)||graph.nodes.length>MAX_NODES)throw Error(`Choose a QuantLab2 graph with at most ${MAX_NODES} nodes.`);const ids=new Set();for(const node of graph.nodes){if(!node||typeof node.id!=='string'||!/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(node.id)||ids.has(node.id)||typeof node.operation!=='string'||!node.request||Array.isArray(node.request)||typeof node.request!=='object')throw Error('Invalid graph node.');ids.add(node.id);function refs(item){if(item&&typeof item==='object'){if(Object.hasOwn(item,'$ref'))throw Error('Use graph connections rather than request references.');for(const child of Object.values(item))refs(child);}}refs(node.request);}for(const edge of graph.edges)if(!ids.has(edge?.from?.node)||!ids.has(edge?.to?.node)||typeof edge?.from?.port!=='string'||typeof edge?.to?.port!=='string')throw Error('Invalid graph connection.');return clone(graph);}
export function createHistory(initial,maximum=100){let current=clone(initial),past=[],future=[];return {current:()=>clone(current),canUndo:()=>past.length>0,canRedo:()=>future.length>0,commit(next){if(finiteDocument(next)===finiteDocument(current))return clone(current);past.push(clone(current));if(past.length>maximum)past.shift();current=clone(next);future=[];return clone(current);},undo(){if(!past.length)return clone(current);future.push(clone(current));current=past.pop();return clone(current);},redo(){if(!future.length)return clone(current);past.push(clone(current));current=future.pop();return clone(current);},reset(next){current=clone(next);past=[];future=[];return clone(current);}};}
export function createGate(){let generation=0;const channels=new Map();return {next(channel='default'){const version=(channels.get(channel)||0)+1;channels.set(channel,version);return {generation,channel,version};},isCurrent(token){return token?.generation===generation&&channels.get(token.channel)===token.version;},invalidate(){generation++;channels.clear();}};}
export function uniqueId(graph,prefix='node'){let id=prefix.replace(/[^A-Za-z0-9_]/g,'_').replace(/^[^A-Za-z]+/,'n_').slice(0,48)||'node',index=1;while(graph.nodes.some(n=>n.id===id+'_'+index))index++;return id+'_'+index;}
export function availablePosition(graph,requested={x:70,y:70},measurements={}){
 const origin={x:requested.x,y:requested.y},width=255,height=280,gap=28;
 if(!Number.isFinite(origin.x)||!Number.isFinite(origin.y))throw Error('Node position must be finite.');
 const occupied=graph.nodes.map(node=>{const point=graph.layout.nodes[node.id];if(!point)return null;const size=measurements[node.id]||{};return {...point,width:Number.isFinite(size.width)&&size.width>0?size.width:width,height:Number.isFinite(size.height)&&size.height>0?size.height:height};}).filter(Boolean);
 const free=point=>occupied.every(rect=>point.x+width+gap<=rect.x||rect.x+rect.width+gap<=point.x||point.y+height+gap<=rect.y||rect.y+rect.height+gap<=point.y);
 if(free(origin))return origin;
 for(let radius=1;radius<=25;radius++){
  const offsets=[];
  for(let x=-radius;x<=radius;x++)for(let y=-radius;y<=radius;y++)if(Math.max(Math.abs(x),Math.abs(y))===radius)offsets.push({x,y});
  offsets.sort((a,b)=>(a.x*a.x+a.y*a.y)-(b.x*b.x+b.y*b.y)||b.x-a.x||b.y-a.y);
  for(const offset of offsets){const point={x:origin.x+offset.x*(width+gap),y:origin.y+offset.y*(height+gap)};if(free(point))return point;}
 }
 throw Error('No free node position found near the viewport.');
}
export function createNode(graph,operation,request,label,position){if(graph.nodes.length>=MAX_NODES)throw Error(`A runnable graph supports at most ${MAX_NODES} nodes.`);const id=uniqueId(graph,operation),next=clone(graph);next.nodes.push({id,operation,request:clone(request),...(label?{label}:{})});next.layout.nodes[id]=position||{x:70+(graph.nodes.length%4)*310,y:70+Math.floor(graph.nodes.length/4)*220};return {graph:next,nodeId:id};}
export function projectDraft(graph,saved,run){
 const body={name:graph.name,hypothesis:graph.hypothesis,notes:'Graph draft; no execution linked.',artifacts:[]};
 if(!run)return {body,evidence:null};
 const receipt=run.receipt,workflow=run.workflow,id=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value),hash=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
 if(!saved||!receipt||!workflow||!id(receipt.id)||!id(receipt.graph_id)||!id(receipt.workflow_id)||receipt.graph_id!==saved.receipt.graph_id||receipt.workflow_id!==workflow.id||!hash(receipt.receipt_hash)||!hash(receipt.graph_receipt_hash)||!hash(receipt.workflow_receipt_hash)||receipt.workflow_receipt_hash!==workflow.receipt_hash||receipt.status!==workflow.status||!Number.isInteger(receipt.graph_revision)||receipt.graph_revision<1||receipt.graph_revision===saved.receipt.revision&&receipt.graph_receipt_hash!==saved.receipt.receipt_hash)throw Error('Reopen the verified run and matching graph before linking project evidence.');
 const stale=receipt.graph_revision!==saved.receipt.revision||finiteDocument(graph)!==finiteDocument(saved.graph),scope=receipt.node_id?'Selected node '+receipt.node_id+' · '+receipt.dependency_mode:'Full graph';
 const label='Graph r'+receipt.graph_revision+' · run '+receipt.id.slice(0,12)+' · '+receipt.status+(stale?' · prior output':'');
 body.artifacts=[{kind:'workflow',id:workflow.id,label}];
 body.notes=['Selected execution: graph '+receipt.graph_id+', revision '+receipt.graph_revision+'.',
  'Run '+receipt.id+'; workflow '+workflow.id+'. '+scope+'.',
  'Graph receipt SHA-256: '+receipt.graph_receipt_hash,
  'Run receipt SHA-256: '+receipt.receipt_hash,
  'Workflow receipt SHA-256: '+receipt.workflow_receipt_hash,
  stale?'The current graph draft differs from this execution. Its hypothesis/settings have not been tested by these outputs.':'This execution matches the selected saved graph revision.'].join('\n');
 return {body,evidence:{label,stale,graph_revision:receipt.graph_revision,run_id:receipt.id,workflow_id:workflow.id}};
}
export function defaultsForSource(source){return {source_id:source.id,params:clone(source.sample_params||{})};}
export function eligibleSources(catalog,includePaid=false){return catalog.filter(source=>['implemented','configurable','ready','available'].includes(source.status)&&(includePaid||source.free_tier!==false));}
export function defaultsForMethod(method){return {method:method.id,params:clone(method.sample_params||{}),hypothesis:''};}

export const BUILTINS=[
 // Data & Variables (Typed intermediate / variable nodes with matching input & output ports)
 {id:'data_dynamic',name:'Data Node (Typed Variable)',group:'Variables',topic:'Typed Variables',operation:'data_value',request:{data_type:'number',literal:10.0,file_path:''}},
 {id:'data_number',name:'Float Variable',group:'Variables',topic:'Typed Variables',operation:'data_value',request:{data_type:'number',literal:1.0,file_path:''}},
 {id:'data_integer',name:'Integer Variable',group:'Variables',topic:'Typed Variables',operation:'data_value',request:{data_type:'integer',literal:20,file_path:''}},
 {id:'data_boolean',name:'Boolean Flag',group:'Variables',topic:'Typed Variables',operation:'data_value',request:{data_type:'boolean',literal:true,file_path:''}},
 {id:'data_string',name:'Text Variable',group:'Variables',topic:'Typed Variables',operation:'data_value',request:{data_type:'string',literal:'AAPL',file_path:''}},
 {id:'data_series',name:'Numeric Series Data',group:'Variables',topic:'Structured Data',operation:'data_value',request:{data_type:'series',literal:[100.0,101.4,100.8,102.9,104.2,103.5,106.1],file_path:''}},
 {id:'data_table',name:'Table / CSV Data',group:'Variables',topic:'Structured Data',operation:'data_value',request:{data_type:'table',literal:[{date:'2025-01-01',value:100.0,volume:1200},{date:'2025-01-02',value:101.5,volume:1450},{date:'2025-01-03',value:100.9,volume:1100},{date:'2025-01-04',value:103.2,volume:1680}],inline_text:'',file_path:''}},
 {id:'data_json',name:'JSON Object Data',group:'Variables',topic:'Structured Data',operation:'data_value',request:{data_type:'json',literal:{label:'config',weight:0.5},file_path:''}},
 {id:'data_image',name:'Image File Data',group:'Variables',topic:'Files & Media',operation:'data_value',request:{data_type:'image',literal:'',file_path:'',data_uri:''}},

 // Data Sources -> Local & Saved
 {id:'dataset',name:'Saved Dataset',group:'Sources',topic:'Local & Saved',operation:'dataset',request:{dataset_id:null}},

 // Data Engineering
 {id:'series_extract',name:'Series Extract',group:'DataOps',topic:'Series & OHLCV',operation:'logic',request:{op:'series_extract',params:{column:'close',timestamp_column:'date'}}},
 {id:'ohlcv_extract',name:'OHLCV Extract',group:'DataOps',topic:'Series & OHLCV',operation:'logic',request:{op:'ohlcv_extract',params:{open:'open',high:'high',low:'low',close:'close',volume:'volume'}}},
 {id:'series_combine',name:'Series Combine',group:'DataOps',topic:'Series & OHLCV',operation:'logic',request:{op:'series_combine',params:{}}},
 {id:'data_filter',name:'Filter Rows',group:'DataOps',topic:'Transform & Clean',operation:'data_op',request:{op:'filter',params:{column:'',operator:'gt',value:0}}},
 {id:'data_select',name:'Select Columns',group:'DataOps',topic:'Transform & Clean',operation:'data_op',request:{op:'select',params:{columns:'',drop_columns:[]}}},
 {id:'data_sort',name:'Sort & Top-K',group:'DataOps',topic:'Transform & Clean',operation:'data_op',request:{op:'sort',params:{column:'',descending:true,limit:100}}},
 {id:'data_dedup',name:'Deduplicate',group:'DataOps',topic:'Transform & Clean',operation:'data_op',request:{op:'deduplicate',params:{columns:''}}},
 {id:'data_impute',name:'Impute Missing',group:'DataOps',topic:'Transform & Clean',operation:'data_op',request:{op:'impute',params:{strategy:'mean',columns:''}}},
 {id:'data_scale',name:'Normalize & Scale',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'scale',params:{method:'zscore',columns:''}}},
 {id:'data_group_scale',name:'Group Standardize',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'group_scale',params:{group_column:'session_date',columns:'value',suffix:'_z'}}},
 {id:'data_group_demean',name:'Group Demean',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'group_demean',params:{column:'value',group_column:'session_date',output:'value_dm'}}},
 {id:'data_lagged_zscore',name:'Lagged Window Standardize',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'lagged_zscore',params:{column:'value',group_column:'',time_column:'event_time',window:52,lag:1,output:'lagged_z',min_std:1e-12}}},
 {id:'data_log_return',name:'Log Return',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'log_return',params:{column:'close',periods:1,lag:0,group_column:'symbol',time_column:'session_date',output:'log_return'}}},
 {id:'data_column_math',name:'Column Math',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'column_math',params:{operator:'div',column_a:'close',column_b:'high',scalar:0,output:'ratio'}}},
 {id:'data_threshold_code',name:'Threshold Code',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'threshold_code',params:{column:'rsi',rule:'bands',low:30,high:70,level:0,other_column:'',output:'code'}}},
 {id:'data_calendar_sum',name:'Calendar Sum',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'calendar_sum',params:{value_column:'hits',time_column:'event_time',window_days:28,group_column:'',output:'hits_28d'}}},
 {id:'data_sample_dates',name:'Sample Dates',group:'DataOps',topic:'Transform & Clean',operation:'data_op',request:{op:'sample_dates',params:{time_column:'session_date',step:20,offset:260,horizon:60}}},
 {id:'data_group_indicator',name:'Grouped Indicator',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'group_indicator',params:{indicator:'ema',period:20,group_column:'symbol',time_column:'session_date',value_column:'close',output:'ema',output_key:'',fast:12,slow:26,signal:9,std_mult:2}}},
 {id:'data_stack',name:'Stack Tables',group:'DataOps',topic:'Join & Group',operation:'data_op',request:{op:'stack',params:{}}},
 {id:'data_group',name:'Group & Aggregate',group:'DataOps',topic:'Join & Group',operation:'data_op',request:{op:'group_aggregate',params:{group_by:'',value_column:'',agg:'mean'}}},
 {id:'data_join',name:'Join Tables',group:'DataOps',topic:'Join & Group',operation:'data_op',request:{op:'join',params:{on:'date',how:'inner'}}},
 {id:'data_lag_diff',name:'Lag & Returns',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'lag_diff',params:{column:'close',mode:'pct_change',periods:1}}},
 {id:'data_split',name:'Train / Test Split',group:'DataOps',topic:'Feature Engineering',operation:'data_op',request:{op:'train_test_split',params:{test_size:0.2,shuffle:false,seed:42}}},
 {id:'asof',name:'Time-Aware As-Of Join',group:'DataOps',topic:'Join & Group',operation:'prepare',request:{dataset_id:null,operations:[{op:'asof_join',dataset_id:null,entity_key:'symbol'}]}},
 {id:'observation_join',name:'Observation Join',group:'DataOps',topic:'Join & Group',operation:'prepare',request:{dataset_id:null,operations:[{op:'observation_join',dataset_id:null,keys:['event_time'],prefix:'joined',how:'inner'}]}},
 {id:'rolling',name:'Rolling Feature',group:'DataOps',topic:'Feature Engineering',operation:'prepare',request:{dataset_id:null,operations:[{op:'rolling',field:'',output:'rolling_mean',window:5,method:'mean',min_periods:3,lag:1,group_by:[],time_field:'event_time'}]}},
 {id:'returns',name:'Simple Period Return',group:'DataOps',topic:'Feature Engineering',operation:'prepare',request:{dataset_id:null,operations:[{op:'returns',field:'',output:'period_return',periods:1,direction:'backward',group_by:[],time_field:'event_time'}]}},
 {id:'labels',name:'Assert Entity Labels',group:'DataOps',topic:'Transform & Clean',operation:'prepare',request:{dataset_id:null,operations:[{op:'set_fields',fields:{symbol:''},assertion:{known_from:'',available_at:null,evidence:''}}]}},

 // Logic & Control Flow
 {id:'constant',name:'Constant Value',group:'Logic',topic:'Values & Math',operation:'logic',request:{op:'constant',params:{data_type:'number',value:0}}},
 {id:'arithmetic',name:'Arithmetic',group:'Logic',topic:'Values & Math',operation:'logic',request:{op:'arithmetic',params:{operator:'add',scalar:0}}},
 {id:'math_transform',name:'Math Transform',group:'Logic',topic:'Values & Math',operation:'logic',request:{op:'math_transform',params:{function:'log',window:20,periods:1}}},
 {id:'compare',name:'Compare',group:'Logic',topic:'Comparisons & Crossovers',operation:'logic',request:{op:'compare',params:{operator:'gt',scalar:0}}},
 ...STRATEGY_LOGIC_PRESETS,
 {id:'crosses_above',name:'Crosses Above',group:'Logic',topic:'Comparisons & Crossovers',operation:'logic',request:{op:'crosses_above',params:{scalar:0}}},
 {id:'crosses_below',name:'Crosses Below',group:'Logic',topic:'Comparisons & Crossovers',operation:'logic',request:{op:'crosses_below',params:{scalar:0}}},
 {id:'bool_and',name:'AND',group:'Logic',topic:'Boolean Logic',operation:'logic',request:{op:'and',params:{}}},
 {id:'bool_or',name:'OR',group:'Logic',topic:'Boolean Logic',operation:'logic',request:{op:'or',params:{}}},
 {id:'bool_not',name:'NOT',group:'Logic',topic:'Boolean Logic',operation:'logic',request:{op:'not',params:{}}},
 {id:'bool_xor',name:'XOR',group:'Logic',topic:'Boolean Logic',operation:'logic',request:{op:'xor',params:{}}},
 {id:'bool_any',name:'Any True',group:'Logic',topic:'Boolean Logic',operation:'logic',request:{op:'any',params:{}}},
 {id:'bool_all',name:'All True',group:'Logic',topic:'Boolean Logic',operation:'logic',request:{op:'all',params:{}}},
 {id:'ctrl_if',name:'If / Else',group:'Logic',topic:'Control Flow',operation:'control',request:{op:'if_else',params:{}}},
 {id:'ctrl_switch',name:'Switch',group:'Logic',topic:'Control Flow',operation:'control',request:{op:'switch',params:{selector:'',cases:{}}}},
 {id:'ctrl_gate',name:'Condition Gate',group:'Logic',topic:'Control Flow',operation:'control',request:{op:'gate',params:{}}},
 {id:'ctrl_foreach',name:'For Each',group:'Logic',topic:'Control Flow',operation:'control',request:{op:'for_each',params:{max_iterations:100}}},
 {id:'ctrl_while',name:'While Loop',group:'Logic',topic:'Control Flow',operation:'control',request:{op:'while_loop',params:{initial:0,step:1,limit:10,max_iterations:100}}},
 {id:'ctrl_merge',name:'Merge Branches',group:'Logic',topic:'Control Flow',operation:'control',request:{op:'merge',params:{}}},

 // Statistics & Econometrics (Eigen + Boost.Math C++20)
 {id:'stat_desc',name:'Descriptive Statistics',group:'Stats',topic:'Summary & Distributions',operation:'stats',request:{op:'descriptive',params:{}}},
 {id:'stat_ttest1',name:'One-Sample t-Test',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'ttest_1sample',popmean:0,alpha:0.05}}},
 {id:'stat_ttest2',name:'Two-Sample Welch t-Test',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'ttest_2sample',alpha:0.05,equal_var:false}}},
 {id:'stat_ttestp',name:'Paired t-Test',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'ttest_paired',alpha:0.05}}},
 {id:'stat_anova',name:'One-Way ANOVA',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'anova_oneway',alpha:0.05}}},
 {id:'stat_chi2',name:'Chi-Square Test',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'chi_square',alpha:0.05}}},
 {id:'stat_mw',name:'Mann-Whitney U Test',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'mann_whitney',alpha:0.05}}},
 {id:'stat_ks',name:'Kolmogorov-Smirnov Test',group:'Stats',topic:'Hypothesis Testing',operation:'stats',request:{op:'hypothesis_test',params:{test:'ks_2sample',alpha:0.05}}},
 {id:'stat_corr',name:'Correlation Matrix',group:'Stats',topic:'Multivariate & Regression',operation:'stats',request:{op:'correlation',params:{method:'pearson'}}},
 {id:'stat_ols',name:'OLS Regression',group:'Stats',topic:'Multivariate & Regression',operation:'stats',request:{op:'ols',params:{target:'',intercept:true,alpha:0.0}}},
 {id:'stat_acf',name:'ACF & PACF',group:'Stats',topic:'Time Series Econometrics',operation:'stats',request:{op:'acf_pacf',params:{nlags:20}}},
 {id:'stat_granger',name:'Granger Causality',group:'Stats',topic:'Time Series Econometrics',operation:'stats',request:{op:'granger',params:{max_lag:2}}},
 {id:'stat_arima',name:'ARIMA',group:'Stats',topic:'Time Series Econometrics',operation:'stats',request:{op:'arima',params:{p:1,d:1,q:1,horizon:10,intercept:true}}},
 {id:'stat_sarima',name:'SARIMA',group:'Stats',topic:'Time Series Econometrics',operation:'stats',request:{op:'sarima',params:{p:1,d:1,q:1,seasonal_period:5,horizon:10,P:1,D:0,Q:1,intercept:true}}},
 {id:'stat_boot',name:'Bootstrap CI',group:'Stats',topic:'Summary & Distributions',operation:'stats',request:{op:'bootstrap',params:{statistic:'mean',n_boot:2000,confidence:0.95,seed:42}}},
 ...STRATEGY_TESTING_PRESETS,

 // Machine Learning & AI (OpenCV ML + LightGBM + Eigen + ONNX Runtime C++20)
 {id:'ml_lgbm_reg',name:'LightGBM Regressor',group:'ML',topic:'Supervised Regression',operation:'ml',request:{op:'train',params:{algorithm:'lightgbm_regressor',target:'',n_estimators:80,learning_rate:0.08,max_depth:6}}},
 {id:'ml_rf_reg',name:'Random Forest Regressor',group:'ML',topic:'Supervised Regression',operation:'ml',request:{op:'train',params:{algorithm:'random_forest_regressor',target:'',n_estimators:100,max_depth:10}}},
 {id:'ml_svm_reg',name:'SVM Regressor',group:'ML',topic:'Supervised Regression',operation:'ml',request:{op:'train',params:{algorithm:'svm_regressor',target:'',kernel:'rbf',C:1.0,epsilon:0.1}}},
 {id:'ml_mlp_reg',name:'MLP Neural Regressor',group:'ML',topic:'Neural & Deep Learning',operation:'ml',request:{op:'train',params:{algorithm:'mlp_regressor',target:'',hidden_units:32,max_iter:300}}},
 {id:'ml_ridge',name:'Ridge / Lasso / ElasticNet',group:'ML',topic:'Supervised Regression',operation:'ml',request:{op:'train',params:{algorithm:'elastic_net',target:'',alpha:1.0,l1_ratio:0.5}}},
 {id:'ml_knn_reg',name:'KNN Regressor',group:'ML',topic:'Supervised Regression',operation:'ml',request:{op:'train',params:{algorithm:'knn_regressor',target:'',n_neighbors:5}}},
 {id:'ml_lgbm_cls',name:'LightGBM Classifier',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'lightgbm_classifier',target:'',n_estimators:80,learning_rate:0.08,max_depth:6}}},
 {id:'ml_rf_cls',name:'Random Forest Classifier',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'random_forest_classifier',target:'',n_estimators:100,max_depth:10}}},
 {id:'ml_svm_cls',name:'SVM Classifier',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'svm_classifier',target:'',kernel:'rbf',C:1.0}}},
 {id:'ml_mlp_cls',name:'MLP Neural Classifier',group:'ML',topic:'Neural & Deep Learning',operation:'ml',request:{op:'train',params:{algorithm:'mlp_classifier',target:'',hidden_units:32,max_iter:300}}},
 {id:'ml_boost_cls',name:'AdaBoost Classifier',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'boost_classifier',target:'',n_estimators:50,max_depth:3}}},
 {id:'ml_logreg',name:'Logistic Regression',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'logistic_regression',target:'',alpha:1.0}}},
 {id:'ml_nb',name:'Gaussian Naive Bayes',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'naive_bayes',target:''}}},
 {id:'ml_knn_cls',name:'KNN Classifier',group:'ML',topic:'Supervised Classification',operation:'ml',request:{op:'train',params:{algorithm:'knn_classifier',target:'',n_neighbors:5}}},
 {id:'ml_kmeans',name:'K-Means Clustering',group:'ML',topic:'Unsupervised & Reduction',operation:'ml',request:{op:'kmeans',params:{n_clusters:3}}},
 {id:'ml_gmm',name:'Gaussian Mixture Model',group:'ML',topic:'Unsupervised & Reduction',operation:'ml',request:{op:'gmm',params:{n_clusters:3}}},
 {id:'ml_pca',name:'PCA Dimensionality Reduction',group:'ML',topic:'Unsupervised & Reduction',operation:'ml',request:{op:'pca',params:{n_components:3,standardize:true}}},
 {id:'ml_anomaly',name:'Anomaly Detection',group:'ML',topic:'Unsupervised & Reduction',operation:'ml',request:{op:'anomaly_detection',params:{contamination:0.05}}},
 {id:'ml_predict',name:'Model Predict',group:'ML',topic:'Inference & Evaluation',operation:'ml',request:{op:'predict',params:{}}},
 {id:'ml_eval',name:'Model Evaluate',group:'ML',topic:'Inference & Evaluation',operation:'ml',request:{op:'evaluate',params:{task:'regression'}}},
 {id:'ml_onnx',name:'ONNX Runtime Inference',group:'ML',topic:'Neural & Deep Learning',operation:'ml',request:{op:'onnx_infer',params:{model_path:''}}},

 // Computer Vision & Imagery (OpenCV 4.12 C++)
 {id:'cv_detect',name:'Object Detection',group:'Vision',topic:'Detection & Labeling',operation:'vision',request:{op:'object_detect',params:{image_path:'',backend:'salient_regions',confidence:0.35,model_path:''}}},
 {id:'cv_autolabel',name:'Auto-Labeling',group:'Vision',topic:'Detection & Labeling',operation:'vision',request:{op:'auto_label',params:{image_path:'',backend:'salient_regions',confidence:0.35,label_format:'coco',model_path:''}}},
 {id:'cv_inspect',name:'Image Inspection',group:'Vision',topic:'Image Processing',operation:'vision',request:{op:'inspect',params:{image_path:''}}},
 {id:'cv_transform',name:'Image Transform',group:'Vision',topic:'Image Processing',operation:'vision',request:{op:'transform',params:{image_path:'',mode:'clahe',ksize:5}}},
 {id:'cv_edges',name:'Edges & Contours',group:'Vision',topic:'Segmentation & Features',operation:'vision',request:{op:'edges_contours',params:{image_path:'',threshold1:60,threshold2:150,min_area:25}}},
 {id:'cv_morph',name:'Morphological Filter',group:'Vision',topic:'Image Processing',operation:'vision',request:{op:'morphology',params:{image_path:'',mode:'open',ksize:5,iterations:1}}},
 {id:'cv_segment',name:'Image Segmentation',group:'Vision',topic:'Segmentation & Features',operation:'vision',request:{op:'segment',params:{image_path:'',mode:'otsu',n_clusters:4}}},
 {id:'cv_features',name:'Keypoint Features',group:'Vision',topic:'Segmentation & Features',operation:'vision',request:{op:'features',params:{image_path:'',detector:'orb',max_keypoints:500}}},
 {id:'cv_change',name:'Change & Optical Flow',group:'Vision',topic:'Detection & Labeling',operation:'vision',request:{op:'change_detect',params:{image_a:'',image_b:'',threshold:25}}},
 {id:'cv_spectral',name:'Spectral Index',group:'Vision',topic:'Remote Sensing',operation:'vision',request:{op:'spectral_index',params:{index:'ndvi'}}},
 {id:'ndvi',name:'GeoTIFF NDVI & Mask',group:'Vision',topic:'Remote Sensing',operation:'raster_features',request:{params:{operation:'ndvi',red_dataset_id:null,nir_dataset_id:null}}},
 {id:'band',name:'GeoTIFF Band Summary',group:'Vision',topic:'Remote Sensing',operation:'raster_features',request:{params:{operation:'band_summary',dataset_id:null,band:'B04'}}},

 // Natural Language & Text (Eigen + OpenCV C++20)
 {id:'nlp_tfidf',name:'TF-IDF Keywords',group:'NLP',topic:'Corpus Analysis',operation:'nlp',request:{op:'tfidf',params:{text_column:'',max_features:200,top_k:5}}},
 {id:'nlp_sim',name:'Document Similarity',group:'NLP',topic:'Corpus Analysis',operation:'nlp',request:{op:'similarity',params:{text_column:'',max_features:300}}},
 {id:'nlp_topics',name:'Topic Modeling',group:'NLP',topic:'Corpus Analysis',operation:'nlp',request:{op:'topic_model',params:{text_column:'',n_topics:3,top_words:6}}},
 {id:'nlp_cluster',name:'Document Clustering',group:'NLP',topic:'Corpus Analysis',operation:'nlp',request:{op:'cluster',params:{text_column:'',n_clusters:3}}},
 {id:'nlp_summarize',name:'Extractive Summary',group:'NLP',topic:'Extraction & Summary',operation:'nlp',request:{op:'summarize',params:{text_column:'',max_sentences:3}}},
 {id:'nlp_entities',name:'Entity Extraction',group:'NLP',topic:'Extraction & Summary',operation:'nlp',request:{op:'extract_entities',params:{text_column:''}}},
 {id:'document',name:'Document Text Extract',group:'NLP',topic:'Extraction & Summary',operation:'document',request:{dataset_id:null,start_page:1,max_pages:100}},
 {id:'text',name:'Structured Text Features',group:'NLP',topic:'Extraction & Summary',operation:'text_features',request:{action:'preview',dataset_ids:[null],text_fields:['text'],company_aliases:{},terms:[]}},

 // Visualizations
 {id:'display_auto',name:'Interactive Display',group:'Visualize',topic:'Interactive Displays',operation:'display',request:{view_mode:'auto',chart_type:'auto',title:'Interactive Display',options:{show_trendline:false,show_ma:false,ma_window:10,show_bands:false,show_points:false,show_grid:true,log_y:false,save_to_disk:false}}},
 {id:'display_table',name:'Interactive Table Display',group:'Visualize',topic:'Interactive Displays',operation:'display',request:{view_mode:'table',chart_type:'table',title:'Interactive Table',options:{save_to_disk:false}}},
 {id:'display_plot',name:'Interactive Plot Display',group:'Visualize',topic:'Interactive Displays',operation:'display',request:{view_mode:'chart',chart_type:'line',title:'Interactive Chart',options:{show_trendline:true,show_ma:false,ma_window:10,show_bands:false,show_points:false,show_grid:true,log_y:false,save_to_disk:false}}},
 {id:'display_candlestick',name:'Candlestick Display',group:'Visualize',topic:'Interactive Displays',operation:'display',request:{view_mode:'chart',chart_type:'candlestick',title:'Candlestick + Volume',options:{show_trendline:false,show_ma:true,ma_window:20,show_bands:false,show_points:false,show_grid:true,log_y:false,save_to_disk:false}}},
 {id:'display_ohlc',name:'OHLC Display',group:'Visualize',topic:'Interactive Displays',operation:'display',request:{view_mode:'chart',chart_type:'ohlc',title:'OHLC Chart',options:{show_trendline:false,show_ma:false,ma_window:20,show_bands:false,show_points:false,show_grid:true,log_y:false,save_to_disk:false}}},
 {id:'plot',name:'Chart / Map / Globe',group:'Visualize',topic:'Charts',operation:'plot',request:{name:'Research plot',spec:{schema:'quantlab2.plot.v1',dataset_id:null,records_hash:null,raw_hash:null,collection:'records',collection_path:[],type:'table',mappings:{},options:{limit:5000}}}},

 // Code & Custom
 {id:'script',name:'Python / SQL / C++ Script',group:'Code',topic:'Scripting',operation:'script',request:{name:'Custom script',language:'python',code:'',inputs:{},dataset_ids:[null],asset_selections:[],timeout_seconds:30}},

 // Listener Triggers & Actions (visible in Listener Studio mode)
 {id:'lst_signal_notify',name:'Signal Notification (Bullish / Bearish / Hold)',group:'ListenerActions',topic:'Notifications',operation:'listener_action',request:{action:'signal_notify',params:{product:'QQQ',focus:'Volatility Regime',direction:'lower_is_bullish',bullish_threshold:0.20,bearish_threshold:0.28,units:'',decimals:3,notify_on_hold:false,send_notification:true}}},
 {id:'lst_metric_notify',name:'Metric Notification (Value Threshold)',group:'ListenerActions',topic:'Notifications',operation:'listener_action',request:{action:'metric_notify',params:{product:'QQQ',metric_name:'21d Predicted Volatility',operator:'gt',threshold:0.28,units:'',decimals:3,severity:'warning',send_notification:true}}},
 {id:'lst_threshold',name:'Threshold Trigger',group:'ListenerActions',topic:'Triggers',operation:'listener_action',request:{action:'threshold_trigger',params:{operator:'gt',threshold:0}}},
 {id:'lst_gate',name:'Condition Gate',group:'ListenerActions',topic:'Triggers',operation:'listener_action',request:{action:'condition_gate',params:{}}},
 {id:'lst_notify',name:'Custom Windows Notification',group:'ListenerActions',topic:'Outputs',operation:'listener_action',request:{action:'notify',params:{title:'QuantLab2 Alert',message:'',severity:'info',send_notification:true}}},
 {id:'lst_log',name:'Log Event',group:'ListenerActions',topic:'Outputs',operation:'listener_action',request:{action:'log_event',params:{label:'Listener Event',message:''}}},
 {id:'lst_webhook',name:'Webhook Dispatch',group:'ListenerActions',topic:'Outputs',operation:'listener_action',request:{action:'webhook',params:{url:'',title:'QuantLab2 Alert',allow_send:false}}}
];

export function enableDataBinding(request){if(RESEARCH_METHODS.has(request.method))return enableResearchBinding(request);if(!DATA_METHODS.has(request.method))throw Error('This model uses explicit parameters or its dedicated selection contract.');const next=clone(request);next.params={...(next.params||{})};for(const key of ['prices','returns','series','observations','quotes','holdout_expiries'])delete next.params[key];next.dataset_id=null;if(!request.method.endsWith('_calibrate'))next.value_field=next.value_field||'close';return next;}
export function removeNodes(graph,identifiers){const ids=new Set(identifiers),next=clone(graph);next.nodes=next.nodes.filter(n=>!ids.has(n.id));next.edges=next.edges.filter(e=>!ids.has(e.from.node)&&!ids.has(e.to.node));next.layout.nodes=Object.fromEntries(Object.entries(next.layout.nodes).filter(([id])=>!ids.has(id)));return next;}
export function createRunLoader({gate,fetchReceipt,fetchWorkflow,fetchGraph,onStart,onCommit,onError,onFinish}){
 let intent=0;
 return {
  intent:()=>intent,
  async open(id,{automatic=false,expectedIntent}={}){
   if(automatic&&expectedIntent!==intent)return null;
   if(!automatic)intent++;
   const token=gate.next('run');onStart?.(id);
   try{
    const receipt=await fetchReceipt(id);
    if(!gate.isCurrent(token))return null;
    const workflow=await fetchWorkflow(receipt.workflow_id);
    if(!gate.isCurrent(token))return null;
    let graph;
    if(fetchGraph){
     graph=await fetchGraph(receipt);
     if(!gate.isCurrent(token))return null;
     if(receipt.id!==id||workflow.id!==receipt.workflow_id||workflow.receipt_hash!==receipt.workflow_receipt_hash||workflow.status!==receipt.status
      ||!graph?.graph||graph.receipt?.graph_id!==receipt.graph_id||graph.receipt.revision!==receipt.graph_revision||graph.receipt.receipt_hash!==receipt.graph_receipt_hash)
      throw Error('The selected run, workflow and saved graph revision do not match. Reopen the run.');
     validateGraphDocument(graph.graph);
    }
    const value={receipt,workflow,...(fetchGraph?{graph}:{})};onCommit(value);return value;
   }catch(error){if(gate.isCurrent(token))onError?.(error);return null;}
   finally{if(gate.isCurrent(token))onFinish?.();}
  }
 };
}
