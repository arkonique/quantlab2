export const SCHEMA='quantlab2.research-graph.v1';
export const DATA_METHODS=new Set(['risk','performance','garch','backtest','walk_forward','stationarity','ou_model','kalman_filter','covariance_model','risk_model','portfolio','multi_asset_backtest','sabr_calibrate','heston_calibrate','ssvi_calibrate','convex_calibrate']);
export const RESEARCH_METHODS=new Set(['factor','factor_model','linear_prediction','nested_research','purged_cv','execution_backtest']);
export const RETROSPECTIVE_METHODS=new Set(['factor','factor_model','linear_prediction','nested_research']);
const unsafe=new Set(['__proto__','prototype','constructor']);
export function clone(value){return value===undefined?undefined:structuredClone(value);}
export function emptyGraph(){return {schema:SCHEMA,name:'Untitled research',hypothesis:'',project_id:null,nodes:[],edges:[],layout:{nodes:{},viewport:{x:0,y:0,zoom:1}}};}
export function pathParts(path){const values=Array.isArray(path)?path:String(path).split('.');if(!values.length||values.some(p=>!['string','number'].includes(typeof p)||String(p)===''||unsafe.has(String(p))))throw Error('Invalid field path.');return values;}
export function getAtPath(value,path){for(const part of pathParts(path)){if(value==null)return undefined;value=value[part];}return value;}
export function setAtPath(value,path,next){const parts=pathParts(path),result=clone(value??{});let current=result;for(let i=0;i<parts.length-1;i++){const key=parts[i],following=parts[i+1];if(current[key]==null)current[key]=/^\d+$/.test(String(following))?[]:{};if(typeof current[key]!=='object')throw Error('A parent field is a scalar.');current=current[key];}current[parts.at(-1)]=clone(next);return result;}
export function parseScalar(type,raw){if(type==='boolean'){if(typeof raw!=='boolean')throw Error('Choose a boolean value.');return raw;}if(type==='number'||type==='integer'){if(raw===null||typeof raw==='string'&&!raw.trim())return null;const number=typeof raw==='number'?raw:Number(String(raw).trim());if(typeof raw==='boolean'||!Number.isFinite(number)||(type==='integer'&&!Number.isInteger(number)))throw Error('Enter a finite '+type+'.');return number;}return raw==null?'':String(raw);}
export function formType(value){return value===null?'null':Array.isArray(value)?'array':typeof value;}
export function finiteDocument(value,maxBytes=2*1024*1024){const seen=new Set();function walk(item,depth){if(depth>40)throw Error('Document is too deeply nested.');if(['undefined','function','symbol','bigint'].includes(typeof item))throw Error('Document must contain JSON values.');if(typeof item==='number'&&!Number.isFinite(item))throw Error('Numbers must be finite.');if(item&&typeof item==='object'){if(seen.has(item))throw Error('Document cannot contain cycles.');seen.add(item);for(const [key,child]of Object.entries(item)){if(unsafe.has(key))throw Error('Unsupported field name.');walk(child,depth+1);}seen.delete(item);}}walk(value,0);const text=JSON.stringify(value);if(new TextEncoder().encode(text).length>maxBytes)throw Error('Document exceeds its size limit.');return text;}
export function enableResearchBinding(request){const result=clone(request);if(!RESEARCH_METHODS.has(result.method))throw Error('This model uses its own explicit input contract.');const fields={factor:['x','y'],factor_model:['factors','y'],linear_prediction:['factors','y'],nested_research:['features','targets','label_end','feature_available_indices'],purged_cv:['label_start','label_end'],execution_backtest:['prices','volumes','target_weights','availability_indices','split_ratios','dividends','tradable','quote_age']}[result.method];result.params={...(result.params||{})};for(const field of fields)delete result.params[field];delete result.dataset_id;result.research_selection={...(result.research_selection||{}),dataset_id:null};return result;}
export function researchModeSelection(request,mode){if(!RETROSPECTIVE_METHODS.has(request.method)||!['strict','retrospective'].includes(mode))throw Error('Choose an analysis mode supported by this method.');const selection=clone(request.research_selection||{});selection.analysis_mode=mode;if(mode==='retrospective')delete selection.as_of;return selection;}
export function hasReviewedPublication(request){return request?.action==='publish'&&/^[0-9a-f]{32}$/.test(request.preview_id||'')&&/^[0-9a-f]{64}$/.test(request.preview_hash||'');}
export function compatible(from,to){if(!from||!to)return false;const a=from.type||from,b=to.type||to;if(a==='dataset')return ['dataset','dataset_id','plot_data'].includes(b);return a===b||b==='value'||b==='any'||(a==='integer'&&b==='number');}
export function isConnected(graph,nodeId,port){return graph.edges.some(e=>e.to.node===nodeId&&e.to.port===port);}
export function addEdge(graph,connection,types={}){const from={node:connection.source??connection.from?.node,port:connection.sourceHandle??connection.from?.port},to={node:connection.target??connection.to?.node,port:connection.targetHandle??connection.to?.port};if(!from.node||!to.node||!from.port||!to.port||from.node===to.node)throw Error('Connect different nodes using compatible ports.');const source=graph.nodes.find(n=>n.id===from.node),target=graph.nodes.find(n=>n.id===to.node);if(!source||!target)throw Error('Connection node is missing.');if(types.from&&types.to&&!compatible(types.from,types.to))throw Error('These port types are incompatible.');const bound=port=>port==='plot_data'?['spec.dataset_id','spec.records_hash','spec.raw_hash']:[port];if(graph.edges.some(e=>e.to.node===to.node&&bound(e.to.port).some(path=>bound(to.port).includes(path))))throw Error('This input already has a connection.');if(connection.from?.path){const extra=connection.from.path;if(!Array.isArray(extra)||extra.length>16||extra.length&&!((source.operation==='model'&&from.port==='result')||(source.operation==='custom_node'&&(from.port==='result'||from.port.startsWith('outputs.')))))throw Error('Only a JSON result accepts a bounded extra path.');for(const part of extra)if(!(Number.isInteger(part)&&part>=0&&part<=200000)&&!(typeof part==='string'&&/^(?:[A-Za-z_][A-Za-z0-9_]*|0|[1-9][0-9]{0,5})$/.test(part)&&!unsafe.has(part)))throw Error('Invalid result path component.');from.path=clone(extra);}if(target.operation==='text_features'&&target.request?.action==='publish')throw Error('Publication must use a preview you explicitly reviewed.');const paths=to.port==='plot_data'?['spec.dataset_id','spec.records_hash','spec.raw_hash']:[to.port];if(paths.some(path=>getAtPath(target.request,path)!=null))throw Error('Clear the literal value before connecting this input.');const next={...clone(graph),edges:[...clone(graph.edges),{from,to}]};const visiting=new Set(),visited=new Set();function visit(id){if(visiting.has(id))throw Error('Connections cannot create a cycle.');if(visited.has(id))return;visiting.add(id);for(const edge of next.edges.filter(e=>e.from.node===id))visit(edge.to.node);visiting.delete(id);visited.add(id);}for(const node of next.nodes)visit(node.id);return next;}
export function validateGraphDocument(graph){finiteDocument(graph);if(!graph||graph.schema!==SCHEMA||!Array.isArray(graph.nodes)||!Array.isArray(graph.edges)||graph.nodes.length>20)throw Error('Choose a QuantLab2 graph with at most 20 nodes.');const ids=new Set();for(const node of graph.nodes){if(!node||typeof node.id!=='string'||!/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(node.id)||ids.has(node.id)||typeof node.operation!=='string'||!node.request||Array.isArray(node.request)||typeof node.request!=='object')throw Error('Invalid graph node.');ids.add(node.id);function refs(item){if(item&&typeof item==='object'){if(Object.hasOwn(item,'$ref'))throw Error('Use graph connections rather than request references.');for(const child of Object.values(item))refs(child);}}refs(node.request);}for(const edge of graph.edges)if(!ids.has(edge?.from?.node)||!ids.has(edge?.to?.node)||typeof edge?.from?.port!=='string'||typeof edge?.to?.port!=='string')throw Error('Invalid graph connection.');return clone(graph);}
export function createHistory(initial,maximum=100){let current=clone(initial),past=[],future=[];return {current:()=>clone(current),canUndo:()=>past.length>0,canRedo:()=>future.length>0,commit(next){if(finiteDocument(next)===finiteDocument(current))return clone(current);past.push(clone(current));if(past.length>maximum)past.shift();current=clone(next);future=[];return clone(current);},undo(){if(!past.length)return clone(current);future.push(clone(current));current=past.pop();return clone(current);},redo(){if(!future.length)return clone(current);past.push(clone(current));current=future.pop();return clone(current);},reset(next){current=clone(next);past=[];future=[];return clone(current);}};}
export function createGate(){let generation=0;const channels=new Map();return {next(channel='default'){const version=(channels.get(channel)||0)+1;channels.set(channel,version);return {generation,channel,version};},isCurrent(token){return token?.generation===generation&&channels.get(token.channel)===token.version;},invalidate(){generation++;channels.clear();}};}
export function uniqueId(graph,prefix='node'){let id=prefix.replace(/[^A-Za-z0-9_]/g,'_').replace(/^[^A-Za-z]+/,'n_').slice(0,48)||'node',index=1;while(graph.nodes.some(n=>n.id===id+'_'+index))index++;return id+'_'+index;}
export function availablePosition(graph,requested={x:70,y:70},measurements={}){
 const origin={x:requested.x,y:requested.y},width=245,height=260,gap=28;
 if(!Number.isFinite(origin.x)||!Number.isFinite(origin.y))throw Error('Node position must be finite.');
 const occupied=graph.nodes.map(node=>{const point=graph.layout.nodes[node.id];if(!point)return null;const size=measurements[node.id]||{};return {...point,width:Number.isFinite(size.width)&&size.width>0?size.width:width,height:Number.isFinite(size.height)&&size.height>0?size.height:height};}).filter(Boolean);
 const free=point=>occupied.every(rect=>point.x+width+gap<=rect.x||rect.x+rect.width+gap<=point.x||point.y+height+gap<=rect.y||rect.y+rect.height+gap<=point.y);
 if(free(origin))return origin;
 for(let radius=1;radius<=20;radius++){
  const offsets=[];
  for(let x=-radius;x<=radius;x++)for(let y=-radius;y<=radius;y++)if(Math.max(Math.abs(x),Math.abs(y))===radius)offsets.push({x,y});
  offsets.sort((a,b)=>(a.x*a.x+a.y*a.y)-(b.x*b.x+b.y*b.y)||b.x-a.x||b.y-a.y);
  for(const offset of offsets){const point={x:origin.x+offset.x*(width+gap),y:origin.y+offset.y*(height+gap)};if(free(point))return point;}
 }
 throw Error('No free node position found near the viewport.');
}
export function createNode(graph,operation,request,label,position){if(graph.nodes.length>=20)throw Error('A runnable graph supports at most 20 nodes.');const id=uniqueId(graph,operation),next=clone(graph);next.nodes.push({id,operation,request:clone(request),...(label?{label}:{})});next.layout.nodes[id]=position||{x:70+(graph.nodes.length%3)*310,y:70+Math.floor(graph.nodes.length/3)*220};return {graph:next,nodeId:id};}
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
 {id:'dataset',name:'Saved dataset',group:'Data',operation:'dataset',request:{dataset_id:null}},
 {id:'select',name:'Select fields',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'select',fields:[]}]}},
 {id:'filter',name:'Filter records',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'filter',field:'',operator:'eq',value:''}]}},
 {id:'rename',name:'Rename fields',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'rename',mapping:{}}]}},
 {id:'returns',name:'Returns / labels',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'returns',field:'',output:'return',periods:1,direction:'backward',group_by:[],time_field:'event_time'}]}},
 {id:'rolling',name:'Lagged rolling feature',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'rolling',field:'',output:'rolling_mean',window:3,method:'mean',min_periods:3,lag:1,group_by:[],time_field:'event_time'}]}},
 {id:'aggregate',name:'Group / aggregate',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'aggregate',group_by:[],metrics:{value:{field:'',method:'mean'}}}]}},
 {id:'asof',name:'Join by available time',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'asof_join',dataset_id:null,entity_key:'symbol'}]}},
 {id:'observation_join',name:'Join observations · retrospective',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'observation_join',dataset_id:null,keys:['event_time'],prefix:'shipping',how:'inner'}]}},
 {id:'labels',name:'Assert entity / feature labels',group:'Prepare',operation:'prepare',request:{dataset_id:null,operations:[{op:'set_fields',fields:{symbol:''},assertion:{known_from:'',available_at:null,evidence:''}}]}},
 {id:'document',name:'Extract document text',group:'Text',operation:'document',request:{dataset_id:null,start_page:1,max_pages:100}},
 {id:'text',name:'Text features / review',group:'Text',operation:'text_features',request:{action:'preview',dataset_ids:[null],text_fields:['text'],company_aliases:{},terms:[]}},
 {id:'ndvi',name:'NDVI + quality mask',group:'Imagery',operation:'raster_features',request:{params:{operation:'ndvi',red_dataset_id:null,nir_dataset_id:null}}},
 {id:'band',name:'Spectral band summary',group:'Imagery',operation:'raster_features',request:{params:{operation:'band_summary',dataset_id:null,band:'B04'}}},
 {id:'plot',name:'Chart / map / globe',group:'Visualize',operation:'plot',request:{name:'Research plot',spec:{schema:'quantlab2.plot.v1',dataset_id:null,records_hash:null,raw_hash:null,collection:'records',collection_path:[],type:'table',mappings:{},options:{limit:5000}}}},
 {id:'signal_listener',name:'Signal listener (Polarity / Rule)',group:'Listeners',operation:'signal_listener',request:{dataset_id:null,mode:'text_polarity',text_fields:['title','headline','summary','body','text'],metric_field:'net_polarity',aggregation:'mean',positive_threshold:0.25,negative_threshold:-0.25,min_evidence:3,positive_label:'Bullish / Positive Signal',negative_label:'Bearish / Negative Signal',notify_windows:true}},
 {id:'script',name:'Custom Python / SQL / C++',group:'Code',operation:'script',request:{name:'Custom analysis',language:'python',code:'',inputs:{},dataset_ids:[null],asset_selections:[],timeout_seconds:30}}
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
