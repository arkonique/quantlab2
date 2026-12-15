import {addEdge,clone,compatible,createNode,enableDataBinding,finiteDocument,getAtPath,RESEARCH_METHODS,DATA_METHODS,setAtPath} from './model.js';
import {inputPorts,outputPorts,nodePorts} from './ports.js';
import {resultNeedsPath} from './custom-nodes.js';
import {emptyHypothesisArray,hypothesisInputConflict} from './strategy-testing.js';

const inputPaths=port=>port==='plot_data'?['spec.dataset_id','spec.records_hash','spec.raw_hash']:[port];
export function inputIsAvailable(graph,node,port){
 const paths=inputPaths(port);
 return !graph.edges.some(edge=>edge.to.node===node.id&&(inputPaths(edge.to.port).some(path=>paths.includes(path))||hypothesisInputConflict(node,edge.to.port,port)))&&
  paths.every(path=>getAtPath(node.request,path)==null||emptyHypothesisArray(node,path));
}
export function looseOrigin(graph,start,caps,advanced){
 if(!start||!['source','target'].includes(start.handleType)||typeof start.nodeId!=='string'||typeof start.handleId!=='string')return null;
 const node=graph.nodes.find(node=>node.id===start.nodeId);if(!node)return null;
 const descriptor=nodePorts(node,graph,caps,advanced,start.handleType==='source').find(port=>port.port===start.handleId);if(!descriptor)return null;
 if(start.handleType==='target'&&!inputIsAvailable(graph,node,descriptor.port))throw Error('Clear the input value or disconnect its existing wire before adding a source.');
 return {nodeId:node.id,port:descriptor.port,handleType:start.handleType,type:descriptor.type,label:descriptor.label,requestFingerprint:finiteDocument(node.request)};
}
export function currentOrigin(graph,origin,caps,advanced){
 if(!origin)return null;
 const current=looseOrigin(graph,{nodeId:origin.nodeId,handleId:origin.port,handleType:origin.handleType},caps,advanced);
 if(!current||current.type!==origin.type||current.requestFingerprint!==origin.requestFingerprint)throw Error('The connection origin changed. Drag from its current socket again.');
 return current;
}
export function compatibleNodes(items,graph,origin,caps,advanced=false){
 const current=currentOrigin(graph,origin,caps,advanced);if(!current)return [];
 return items.flatMap(item=>{
  let request=clone(item.request);
  if(current.handleType==='source'&&['dataset','dataset_id'].includes(current.type)&&item.operation==='model'&&(RESEARCH_METHODS.has(request.method)||DATA_METHODS.has(request.method)))request=enableDataBinding(request);
  const candidate={id:'candidate',operation:item.operation,request},inputs=current.handleType==='source';
  const ports=(inputs?inputPorts(candidate,caps,advanced):outputPorts(candidate,caps,advanced)).filter(port=>inputs?compatible(current.type,port.type):compatible(port.type,current.type));
  return ports.length?[{...item,request,connectionPorts:ports,connectionDirection:inputs?'input':'output'}]:[];
 });
}
export function connectedInsertion(graph,item,origin,portId,position,caps,advanced=false,resultPath){
 const current=currentOrigin(graph,origin,caps,advanced),candidate=compatibleNodes([item],graph,current,caps,advanced)[0];
 const selected=candidate?.connectionPorts.find(port=>port.port===portId);if(!selected)throw Error('Choose an explicitly compatible port.');
 let request=clone(candidate.request);
 if(current.handleType==='source')for(const path of inputPaths(selected.port))request=setAtPath(request,path,null);
 const created=createNode(graph,candidate.operation,request,candidate.name,position),forward=current.handleType==='source';
 const from=forward?{node:current.nodeId,port:current.port}:{node:created.nodeId,port:selected.port};
 const to=forward?{node:created.nodeId,port:selected.port}:{node:current.nodeId,port:current.port};
 const fromType=forward?current.type:selected.type,toType=forward?selected.type:current.type;
 const resultNode=forward?graph.nodes.find(node=>node.id===current.nodeId):{operation:candidate.operation};
 const needsPath=fromType==='json'&&resultPath===undefined&&resultNeedsPath(resultNode,from.port);
 if(resultPath!==undefined)from.path=clone(resultPath);
 const connection={from,to};
 return {...created,graph:needsPath?created.graph:addEdge(created.graph,connection,{from:{type:fromType},to:{type:toType}}),connection,needsPath,port:selected};
}
