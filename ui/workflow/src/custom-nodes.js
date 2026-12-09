import {clone,finiteDocument,parseScalar} from './model.js';

export const CUSTOM_NODE_API='/api/research/custom-nodes';
export const CUSTOM_SOURCE_LIMIT=256*1024;
const unsafe=new Set(['__proto__','constructor','prototype']);
export const customName=definition=>definition?.name||definition?.function||'Custom node';

export function customInventory(value){
 if(!value||!Array.isArray(value.nodes)||!Array.isArray(value.errors))throw Error('Custom-node inventory is unavailable.');
 return {nodes:value.nodes,errors:value.errors,directory:typeof value.directory==='string'?value.directory:''};
}
export async function readCustomSource(file){
 if(!file||typeof file.name!=='string'||!/^.*\.(py|cpp)$/i.test(file.name)||/[\\/\x00-\x1f\x7f]/.test(file.name))throw Error('Choose a Python .py or C++ .cpp file.');
 if(!Number.isSafeInteger(file.size)||file.size<1||file.size>CUSTOM_SOURCE_LIMIT)throw Error('Custom-node files must contain 1–256 KiB of UTF-8 source.');
 const bytes=await file.arrayBuffer();if(bytes.byteLength!==file.size||bytes.byteLength>CUSTOM_SOURCE_LIMIT)throw Error('The selected source file changed while being read.');
 let code;try{code=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);}catch{throw Error('Save the source file as UTF-8 before importing it.');}
 return {filename:file.name,code};
}
export function customLibraryNodes(nodes=[]){
 return nodes.filter(node=>node&&typeof node.id==='string'&&node.template?.definition).map(node=>{
  finiteDocument(node.template);
  return {id:'custom:'+node.id,name:node.name||customName(node.definition),group:'Custom',path:['Custom nodes',node.category||'Uncategorized'],
   operation:'custom_node',request:clone(node.template),aliases:[node.language,node.filename,node.function,node.description].filter(Boolean).join(' ')};
 });
}
export function customSchema(parameter){
 if(parameter?.schema&&typeof parameter.schema==='object')return parameter.schema;
 const type=parameter?.type||'json';return typeof type==='object'?type:{type:type.toLowerCase()};
}
export function customType(schema){
 const value=typeof schema==='string'?schema:schema?.type;
 if(Array.isArray(value))return value.find(type=>type!=='null')||'json';
 return typeof value==='string'?value.toLowerCase():'json';
}
export function customDefault(schema){
 if(schema&&Object.hasOwn(schema,'default'))return clone(schema.default);
 if(customType(schema)==='array'&&Array.isArray(schema.prefixItems))return schema.prefixItems.map(customDefault);
 return ({string:'',boolean:false,number:null,integer:null,array:[],object:{},dataset:null,dataset_id:null})[customType(schema)]??null;
}
export function customParameters(definition){return Array.isArray(definition?.parameters)?definition.parameters.filter(parameter=>typeof parameter?.name==='string'&&!unsafe.has(parameter.name)):[];}
export function datasetParameter(parameter){return ['dataset','dataset_id'].includes(String(parameter?.type||'').toLowerCase())||['dataset','dataset_id'].includes(customType(customSchema(parameter)))||customSchema(parameter).format==='dataset_id';}
export function customInputPorts(request){return customParameters(request?.definition).map(parameter=>({port:'inputs.'+parameter.name,
 type:datasetParameter(parameter)?'dataset_id':'json',
 label:parameter.label||parameter.name,value_type:customSchema(parameter)}));}
export function customOutputPorts(request){
 const declared=Array.isArray(request?.definition?.outputs)?request.definition.outputs:[];
 return [...declared.filter(output=>typeof output?.name==='string'&&!unsafe.has(output.name)).map(output=>({port:'outputs.'+output.name,type:'json',label:output.label||output.name,value_type:customSchema(output)})),
  ...declared.filter(output=>typeof output?.name==='string'&&!unsafe.has(output.name)).map(output=>({port:'artifacts.'+output.name,type:'artifact_id',label:output.name+' artifact'})),
  {port:'result',type:'json',label:'All outputs'},{port:'script_id',type:'script_id',label:'Run'},{port:'artifact_id',type:'artifact_id',label:'Artifact · '+(declared[0]?.name||'first output')}];
}
export function customResultValue(output,port){return port==='result'?(output?.result??output?.outputs):port.startsWith('outputs.')?output?.outputs?.[port.slice(8)]:undefined;}
export function resultNeedsPath(node,port){return port==='result'&&['model','custom_node'].includes(node?.operation);}
export function customTimeout(raw){const value=Number(raw);if(raw===''||!Number.isInteger(value)||value<1||value>300)throw Error('Use a whole-number runtime limit from 1 to 300 seconds.');return value;}
export function customScalar(type,raw){const value=parseScalar(type,raw);if(type==='integer'&&value!==null&&!Number.isSafeInteger(value))throw Error('Browser integer inputs must be between −9007199254740991 and 9007199254740991. Use the terminal or SDK for larger exact integers.');return value;}
export async function loadCustomOutput(api,identity){
 if(!identity||!/^[0-9a-f]{32}$/.test(identity.script_id||''))throw Error('Select a retained custom-node execution.');
 const value=await api('/api/research/custom-node-runs/'+identity.script_id);
 if(value?.script_id!==identity.script_id||value.status!=='succeeded'||!value.outputs||typeof value.outputs!=='object'||Array.isArray(value.outputs)||['definition_sha256','source_sha256','signature_sha256','outputs_hash'].some(key=>typeof identity[key]!=='string'||value[key]!==identity[key]))throw Error('The retained custom result does not match the selected execution.');
 return value;
}
export function pendingCustomFavorites(ids){return Array.isArray(ids)?[...new Set(ids.filter(id=>typeof id==='string'&&/^custom:[0-9a-f]{32}$/.test(id)))].slice(0,128):[];}

// JSON parsing can round int64 values; their retained artifact still has exact bytes.
export function unsafeDeclaredInteger(value,schema){
 if(value===null||value===undefined)return false;
 const type=customType(schema);
 if(type==='integer')return typeof value==='number'&&!Number.isSafeInteger(value);
 if(type==='array'&&Array.isArray(value))return value.some((item,index)=>unsafeDeclaredInteger(item,schema.prefixItems?.[index]||schema.items||{type:'json'}));
 if(type==='object'&&value&&typeof value==='object'&&!Array.isArray(value))return Object.entries(value).some(([key,item])=>unsafeDeclaredInteger(item,schema.properties?.[key]||schema.values||{type:'json'}));
 return false;
}
export function impreciseCustomOutputs(values,definition){
 return (Array.isArray(definition?.outputs)?definition.outputs:[]).filter(output=>unsafeDeclaredInteger(values?.[output.name],customSchema(output))).map(output=>output.name);
}
