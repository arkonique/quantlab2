import {clone,validateGraphDocument} from './model.js';

const id=value=>typeof value==='string'&&/^[a-z][a-z0-9_-]{0,63}$/.test(value);
const receiptId=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value);
const hash=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
function savedStudyGraph(saved){
 if(!saved?.receipt||!receiptId(saved.receipt.graph_id)||!Number.isInteger(saved.receipt.revision)||saved.receipt.revision<1||!hash(saved.receipt.receipt_hash))throw Error('The installed study did not return a saved graph.');
 validateGraphDocument(saved.graph);
}

export function studyList(value){
 if(!value||!Array.isArray(value.examples)||value.examples.length>30)throw Error('The bundled study list could not be read.');
 const seen=new Set();
 return value.examples.map(item=>{
  if(!item||!id(item.id)||seen.has(item.id)||typeof item.name!=='string'||!item.name.trim()||typeof item.question!=='string')throw Error('The bundled study list contains an invalid entry.');
  seen.add(item.id);
  for(const field of ['sources','limitations','requirements','workflow_names'])if(item[field]!==undefined&&(!Array.isArray(item[field])||item[field].length>30))throw Error('The bundled study details could not be read.');
  for(const field of ['limitations','requirements','workflow_names'])if(item[field]?.some(note=>typeof note!=='string'))throw Error('The bundled study notes could not be read.');
  if(item.sources?.some(source=>!source||typeof source!=='object'||!['source_id','name','role','coverage','clock_note'].every(key=>source[key]===undefined||typeof source[key]==='string')))throw Error('The bundled study sources could not be read.');
  return clone(item);
 });
}

export async function installStudy(api,studyId){
 if(!id(studyId))throw Error('Choose a bundled study.');
 const value=await api('/api/research/examples/'+encodeURIComponent(studyId)+'/install',{}),saved=value?.graph;
 if(value?.example_id!==undefined&&value.example_id!==studyId)throw Error('The installed study identity does not match the selection.');
 savedStudyGraph(saved);
 if(value.graphs!==undefined){
  if(!Array.isArray(value.graphs)||!value.graphs.length||value.graphs.length>30)throw Error('The companion workflow list could not be read.');
  value.graphs.forEach(savedStudyGraph);
  const identities=value.graphs.map(item=>item.receipt.graph_id);
  if(new Set(identities).size!==identities.length||!identities.includes(saved.receipt.graph_id))throw Error('The companion workflow identities do not match the primary graph.');
 }
 if(value.project&&!receiptId(value.project.project_id))throw Error('The installed study project identity could not be read.');
 if(!Array.isArray(value.datasets)||value.datasets.some(dataset=>!receiptId(dataset?.id)))throw Error('The installed study dataset identities could not be read.');
 return value;
}

export async function openInstalledStudy({api,studyId,preserve,refresh,open,isCurrent}){
 const value=await installStudy(api,studyId);
 if(!isCurrent())return null;
 preserve();await refresh();
 if(!isCurrent())return null;
 const opened=await open(value.graph.receipt.graph_id);
 if(opened===null)throw Error('The study was installed but could not be opened. Reopen it from Saved graphs.');
 return opened?value:null;
}

// Keep an unsaved new canvas as well as saved graph drafts when opening a study.
export function studyReturnDraft({graph,saved,run,selected,runs}){
 validateGraphDocument(graph);
 return clone({graph,saved:saved||null,run:run||null,selected:selected||null,runs:runs||[]});
}
