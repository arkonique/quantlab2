const finite=value=>typeof value==='number'&&Number.isFinite(value);
const clock=value=>typeof value==='string'&&/^\d{4}-\d\d-\d\dT.+(?:Z|[+-]\d\d:\d\d)$/.test(value)&&Number.isFinite(Date.parse(value));
export function modelSeries(experiment,limit=5000){
 limit=Math.max(2,Math.min(20000,Math.floor(Number(limit))||5000));
 const found=[],seen=new Set();
 function add(values,path,rows){
  if(found.length>=40||values.length<2||!values.some(finite))return;
  const key=path.join(' / ');if(seen.has(key))return;seen.add(key);
  let times=rows?.map(row=>row.event_time),axis='Observation index (ordinal; no source clock)';
  if(!times?.every(clock))times=undefined;
  if(times)axis='Retained output-row event time';
  const indices=values.length<=limit?values.map((_,i)=>i):Array.from({length:limit},(_,i)=>Math.floor(i*(values.length-1)/(limit-1)));
  found.push({id:key,label:key,x:indices.map(i=>times?times[i]:i),y:indices.map(i=>finite(values[i])?values[i]:null),axis,
   total:values.length,examined:indices.length,missing:indices.filter(i=>!finite(values[i])).length});
 }
 function walk(value,path,depth){
  if(depth>7||found.length>=40||!value||typeof value!=='object')return;
  if(Array.isArray(value)){
   if(value.every(v=>v===null||typeof v==='number'))add(value,path);
   else if(value.length&&value.every(v=>v&&typeof v==='object'&&!Array.isArray(v))){
    const keys=[...new Set(value.slice(0,20).flatMap(Object.keys))].slice(0,30);
    for(const key of keys){const values=value.map(row=>row[key]);if(values.every(v=>v===null||v===undefined||typeof v==='number'))add(values,[...path,key],value);}
   }
   return;
  }
  for(const[key,item]of Object.entries(value).slice(0,100))walk(item,[...path,key],depth+1);
 }
 walk(experiment?.result,[],0);return found;
}
export function diagnosticRows(experiment){
 const rows=[];function walk(value,path,depth){if(depth>5||rows.length>=100)return;if(value===null||['string','number','boolean'].includes(typeof value))rows.push({label:path.join(' / '),value});else if(Array.isArray(value))value.slice(0,20).forEach((v,i)=>walk(v,[...path,String(i+1)],depth+1));else if(value&&typeof value==='object')Object.entries(value).forEach(([k,v])=>walk(v,[...path,k],depth+1));}
 for(const key of ['diagnostics','diagnostic','warnings','acceptance','quality'])if(experiment?.result?.[key]!==undefined)walk(experiment.result[key],[key],0);
 if(experiment?.warnings)walk(experiment.warnings,['Source / model warning'],0);return rows;
}
