import {finiteDocument,SCHEMA} from './model.js';
import {isStrategyTesting} from './strategy-testing.js';

const id=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value);
const hash=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
const ordered=value=>Array.isArray(value)?value.map(ordered):value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(key=>[key,ordered(value[key])])):value;

// This comparison is for displaying output only. Saving and replay keep the full graph.
export function executionEquivalent(left,right){
 try{
  if(left?.schema!==SCHEMA||right?.schema!==SCHEMA||!Array.isArray(left.nodes)||!Array.isArray(right.nodes)||!Array.isArray(left.edges)||!Array.isArray(right.edges))return false;
  finiteDocument(left);finiteDocument(right);
  const withoutLayout=graph=>Object.fromEntries(Object.entries(graph).filter(([key])=>key!=='layout'));
  return JSON.stringify(ordered(withoutLayout(left)))===JSON.stringify(ordered(withoutLayout(right)));
 }catch{return false;}
}

function boundGraph(saved,receipt){
 return !!saved?.graph&&id(receipt?.graph_id)&&Number.isInteger(receipt.graph_revision)&&receipt.graph_revision>0&&hash(receipt.graph_receipt_hash)
  &&saved.receipt?.graph_id===receipt.graph_id&&saved.receipt.revision===receipt.graph_revision&&saved.receipt.receipt_hash===receipt.graph_receipt_hash;
}

export function runView(graph,saved,run){
 const originRevision=Number.isInteger(run?.receipt?.graph_revision)?run.receipt.graph_revision:null;
 const result={stale:false,layoutOnly:false,unsavedLayout:false,originRevision};
 if(!run)return result;
 const origin=run.graph!==undefined?(boundGraph(run.graph,run.receipt)?run.graph:null):(boundGraph(saved,run.receipt)?saved:null);
 if(!origin||saved?.receipt?.graph_id!==run.receipt?.graph_id||!executionEquivalent(graph,origin.graph))return {...result,stale:true};
 result.layoutOnly=finiteDocument(ordered(graph))!==finiteDocument(ordered(origin.graph));
 result.unsavedLayout=!!saved&&executionEquivalent(graph,saved.graph)&&finiteDocument(ordered(graph))!==finiteDocument(ordered(saved.graph));
 return result;
}

export function preferredOutput(run){
 if(run?.receipt?.status!=='completed'||run.workflow?.status!=='completed'||!boundGraph(run.graph,run.receipt))return null;
 const graph=run.graph.graph,steps=run.workflow.steps;
 if(!Array.isArray(graph.nodes)||!Array.isArray(graph.edges)||!Array.isArray(steps))return null;
 const completed=steps.filter(step=>step.status==='completed'&&graph.nodes.some(node=>node.id===step.step_id));
 const ids=new Set(completed.map(step=>step.step_id));
 const terminal=completed.filter(step=>!graph.edges.some(edge=>edge.from.node===step.step_id&&ids.has(edge.to.node)));
 const last=predicate=>terminal.findLast(predicate);
 const plot=last(step=>graph.nodes.find(node=>node.id===step.step_id)?.operation==='plot'&&id(step.output?.plot_id));
 if(plot)return {nodeId:plot.step_id,dock:'chart',plotId:plot.output.plot_id};
 const data=last(step=>id(step.output?.dataset_id)||id(step.output?.experiment_id)||graph.nodes.find(node=>node.id===step.step_id)?.operation==='custom_node'&&step.output?.kind==='custom_node'&&id(step.output?.script_id)||graph.nodes.find(node=>node.id===step.step_id)?.operation==='stats'&&isStrategyTesting(graph.nodes.find(node=>node.id===step.step_id)?.request)&&hash(step.output?.blob_hash));
 return data?{nodeId:data.step_id,dock:'data'}:null;
}
