import {customInputPorts,customOutputPorts} from './custom-nodes.js';
const title=value=>String(value).replace(/_/g,' ').replace(/\b\w/g,letter=>letter.toUpperCase());
export const portName=port=>({dataset:'Data',dataset_id:'Dataset',plot_data:'Data',script_id:'Run',experiment_id:'Experiment',result:'Result',signal:'Signal',preview_id:'Preview',preview_hash:'Preview hash'}[port]||port.replace(/^params\./,'').replace(/^research_selection\./,'').replace(/_/g,' '));

export function inputPorts(node,caps,advanced=false){
 const output=[],add=(port,type='dataset_id',label)=>{if(!output.some(p=>p.port===port))output.push({port,type,label:label||portName(port)});},r=node.request;
 if(node.operation==='dataset')return output;
 if(node.operation==='custom_node')return customInputPorts(r).concat((r.dataset_ids||[]).map((_,index)=>({port:'dataset_ids.'+index,type:'dataset_id',label:'Extra data '+(index+1)})),(r.asset_selections||[]).map((_,index)=>({port:'asset_selections.'+index+'.dataset_id',type:'dataset_id',label:'File '+(index+1)})));
 if(['prepare','document','signal_listener'].includes(node.operation))add('dataset_id');
 if(node.operation==='prepare')r.operations?.forEach((op,i)=>{if(['asof_join','observation_join'].includes(op.op))add(`operations.${i}.dataset_id`,'dataset_id',op.op==='observation_join'?'Observation table':'Feature table');});
 if(node.operation==='text_features'&&r.action!=='publish')(r.dataset_ids?.length?r.dataset_ids:[null]).forEach((_,i)=>add(`dataset_ids.${i}`,'dataset_id','Text '+(i+1)));
 if(node.operation==='raster_features'){if(r.params?.operation==='ndvi'){add('params.red_dataset_id','dataset_id','Red · B04');add('params.nir_dataset_id','dataset_id','NIR · B08');add('params.scl_dataset_id','dataset_id','SCL · optional');}else add('params.dataset_id');}
 if(node.operation==='plot')add('plot_data','dataset','Data');
 if(node.operation==='script'){(r.dataset_ids?.length?r.dataset_ids:[null]).forEach((_,i)=>add(`dataset_ids.${i}`,'dataset_id','Data '+(i+1)));r.asset_selections?.forEach((_,i)=>add(`asset_selections.${i}.dataset_id`,'dataset_id','File '+(i+1)));}
 if(node.operation==='publish'){add('script_id','script_id');add('artifact_id','artifact_id');}
 if(node.operation==='model'){
  if(r.research_selection)add('research_selection.dataset_id');else if(Object.hasOwn(r,'dataset_id'))add('dataset_id');
  for(const key of ['surface_fit_id','rate_curve_fit_id'])if(Object.hasOwn(r,key))add(key,'experiment_id',title(key));
  if(advanced)for(const[key,value]of Object.entries(r.params||{}))add('params.'+key,'json',title(key));
 }
 if(advanced&&node.operation==='fetch')for(const key of Object.keys(r.params||{}))add('params.'+key,'json',title(key));
 return output;
}
export function outputPorts(node,caps,advanced=false){if(node.operation==='custom_node'){const ports=customOutputPorts(node.request);return advanced?ports:ports.filter(port=>port.port!=='result');}const descriptors=caps.operations?.[node.operation]?.outputs||{};let ports=Object.entries(descriptors).map(([port,info])=>({port,...info,label:portName(port)}));if(node.operation==='text_features'&&node.request.action==='publish')ports=ports.filter(p=>!p.port.startsWith('preview_'));
 if(node.operation==='script')ports=ports.filter(p=>p.port!=='artifact_id:N').concat({port:'artifact_id:0',type:'artifact_id',label:'Output 1'});
 return advanced?ports:ports.filter(p=>['dataset','result','signal','experiment_id','script_id','artifact_id:0','plot_id'].includes(p.port));}

export function nodePorts(node,graph,caps,advanced,output){
 const ports=output?outputPorts(node,caps,advanced):inputPorts(node,caps,advanced);
 for(const edge of graph.edges){const endpoint=output?edge.from:edge.to;if(endpoint.node!==node.id||ports.some(port=>port.port===endpoint.port))continue;
  const type=(output?caps.operations?.[node.operation]?.outputs?.[endpoint.port]?.type:null)||(endpoint.port.startsWith('artifact_id:')?'artifact_id':endpoint.port.endsWith('dataset_id')?'dataset_id':endpoint.port.endsWith('_fit_id')?'experiment_id':endpoint.port.endsWith('_hash')?'sha256':'json');
  ports.push({port:endpoint.port,type,label:portName(endpoint.port)});
 }
 return ports;
}
