export const STRATEGY_TESTING_OPS=new Set(['permutation_test','block_bootstrap','strategy_compare','monte_carlo_paths','multiple_testing']);
const topic='Strategy Testing & Robustness';
const permutation={mode:'monte_carlo',alternative:'greater',n_resamples:1999,seed:42,alpha:0.05};
const bootstrap={statistic:'mean',block_length:5,n_resamples:1999,confidence:0.95,seed:42,periods_per_year:252};

export const STRATEGY_TESTING_PRESETS=[
 {id:'test_permutation_paired',name:'Monte Carlo Paired Permutation Test',group:'Stats',topic,operation:'stats',request:{op:'permutation_test',params:{design:'paired',statistic:'mean_difference',...permutation}}},
 {id:'test_permutation_independent',name:'Two-Sample Permutation Test',group:'Stats',topic,operation:'stats',request:{op:'permutation_test',params:{design:'independent',statistic:'mean_difference',...permutation,alternative:'two_sided'}}},
 {id:'test_permutation_signal',name:'Signal Alignment Permutation Test',group:'Stats',topic,operation:'stats',request:{op:'permutation_test',params:{design:'circular',statistic:'mean_product',...permutation}}},
 {id:'test_bootstrap_moving',name:'Moving Block Bootstrap',group:'Stats',topic,operation:'stats',request:{op:'block_bootstrap',params:{method:'moving',...bootstrap}}},
 {id:'test_bootstrap_circular',name:'Circular Block Bootstrap',group:'Stats',topic,operation:'stats',request:{op:'block_bootstrap',params:{method:'circular',...bootstrap}}},
 {id:'test_bootstrap_stationary',name:'Stationary Bootstrap',group:'Stats',topic,operation:'stats',request:{op:'block_bootstrap',params:{method:'stationary',...bootstrap}}},
 {id:'test_strategy_benchmark',name:'Strategy vs Benchmark Test',group:'Stats',topic,operation:'stats',request:{op:'strategy_compare',params:{method:'stationary',block_length:5,n_resamples:1999,confidence:0.95,alternative:'greater',null_value:0,alpha:0.05,seed:42}}},
 {id:'test_monte_carlo_paths',name:'Monte Carlo Strategy Path Stress',group:'Stats',topic,operation:'stats',request:{op:'monte_carlo_paths',params:{method:'stationary',block_length:5,horizon:252,n_paths:1999,initial_wealth:1,drawdown_threshold:0.2,ruin_threshold:0,confidence:0.95,seed:42}}},
 {id:'test_multiple_correction',name:'Test Family Correction (Holm / BH / BY)',group:'Stats',topic,operation:'stats',request:{op:'multiple_testing',inputs:{p_values:[null,null]},params:{method:'holm',alpha:0.05,hypothesis_ids:['hypothesis_1','hypothesis_2'],family_id:'',complete_family_declared:false}}},
];

export const STRATEGY_LOGIC_PRESETS=[
 {id:'scalar_compare',name:'Scalar Comparison',group:'Logic',topic:'Comparisons & Crossovers',operation:'logic',request:{op:'scalar_compare',a:null,b:null,params:{operator:'lt',scalar:0.05}}}
];

export function isStrategyTesting(request){return STRATEGY_TESTING_OPS.has(String(request?.op||'').toLowerCase());}
export function isScalarComparison(request){return String(request?.op||'').toLowerCase()==='scalar_compare';}
export function hypothesisInputConflict(node,left,right){
 return node?.operation==='stats'&&node.request?.op==='multiple_testing'&&(left==='inputs.p_values'&&/^inputs\.p_values\.\d+$/.test(right)||right==='inputs.p_values'&&/^inputs\.p_values\.\d+$/.test(left));
}
export function emptyHypothesisArray(node,port){return node?.operation==='stats'&&node.request?.op==='multiple_testing'&&port==='inputs.p_values'&&Array.isArray(node.request.inputs?.p_values)&&node.request.inputs.p_values.every(value=>value==null);}

export function strategyChoices(request,key){
 const op=String(request?.op||'').toLowerCase(),params=request?.params||{};
 if(isScalarComparison(request)&&key==='operator')return ['lt','lte','gt','gte','eq','neq'];
 if(!STRATEGY_TESTING_OPS.has(op))return null;
 if(key==='method')return op==='multiple_testing'?['holm','bh','by']:['moving','circular','stationary','iid'];
 if(key==='mode')return ['monte_carlo','exact'];
 if(key==='design')return ['paired','independent','association','circular'];
 if(key==='alternative')return ['greater','less','two_sided'];
 if(key==='statistic')return op==='permutation_test'?
  (['association','circular'].includes(params.design)?['correlation','mean_product']:['mean_difference']):
  ['mean','median','std','sharpe','total_return','max_drawdown'];
 return null;
}

export function strategyParamUpdate(request,key,value){
 const params={...(request?.params||{}),[key]:value};
 if(request?.op==='permutation_test'&&key==='design'){
  const options=strategyChoices({...request,params},'statistic');
  if(!options.includes(params.statistic))params.statistic=['association','circular'].includes(value)?'correlation':'mean_difference';
 }
 return params;
}

export function strategyInputDescriptors(request){
 const op=String(request?.op||'').toLowerCase();
 if(op==='multiple_testing'){
  const values=request.inputs?.p_values;
  return [{port:'inputs.p_values',type:'array',label:'P-values array'},
   ...(Array.isArray(values)?values:[]).map((_,index)=>({port:'inputs.p_values.'+index,type:'number',label:request.params?.hypothesis_ids?.[index]||'Hypothesis '+(index+1)}))];
 }
 if(op==='permutation_test'){
  const paired=request.params?.design==='paired',signal=request.params?.design==='circular'&&request.params?.statistic==='mean_product';
  return [{port:'series',type:'series',label:signal?'Forward returns':paired?'Strategy / sample A':'Series X'},
   {port:'series_b',type:'series',label:signal?'Already-lagged signal':paired?'Benchmark / sample B':'Series Y'}];
 }
 if(op==='strategy_compare')return [{port:'series',type:'series',label:'Strategy net returns'},{port:'series_b',type:'series',label:'Benchmark net returns'}];
 if(op==='block_bootstrap'||op==='monte_carlo_paths')return [{port:'series',type:'series',label:op==='monte_carlo_paths'?'Historical net returns':'Ordered observations'}];
 return null;
}

export function strategyOutputDescriptors(request,advanced=false){
 const op=String(request?.op||'').toLowerCase();
 if(!STRATEGY_TESTING_OPS.has(op))return null;
 if(op==='multiple_testing')return [
  {port:'adjusted_p_values',type:'array',label:'Adjusted p-values'},
  {port:'rejected',type:'array',label:'Rejection flags'},
  ...Array.from({length:Math.min(32,Array.isArray(request.inputs?.p_values)?request.inputs.p_values.length:request.params?.hypothesis_ids?.length||0)},(_,index)=>[
   {port:'adjusted_p_values.'+index,type:'number',label:(request.params?.hypothesis_ids?.[index]||'Hypothesis '+(index+1))+' adjusted p'},
   {port:'rejected.'+index,type:'boolean',label:(request.params?.hypothesis_ids?.[index]||'Hypothesis '+(index+1))+' reject'}]).flat(),
  {port:'correction_table',type:'table',label:'Hypothesis family'},
  {port:'rejection_count',type:'integer',label:'Rejection count'},
  {port:'result',type:'json',label:'Correction result'}];
 const fields=[{port:'estimate',type:'number',label:op==='monte_carlo_paths'?'Terminal wealth estimate':'Estimate'}];
 if(['permutation_test','strategy_compare'].includes(op))fields.push({port:'p_value',type:'number',label:'P-value'},{port:'reject_null',type:'boolean',label:'Reject null'});
 if(op!=='permutation_test')fields.push({port:'ci_lower',type:'number',label:op==='monte_carlo_paths'?'Wealth interval low':'CI lower'},{port:'ci_upper',type:'number',label:op==='monte_carlo_paths'?'Wealth interval high':'CI upper'});
 if(op==='monte_carlo_paths')fields.push({port:'drawdown_probability',type:'number',label:'Drawdown probability'},{port:'ruin_probability',type:'number',label:'Ruin probability'});
 fields.push({port:'inference_available',type:'boolean',label:'Inference available'});
 return [...fields,{port:'replicates',type:'series',label:op==='monte_carlo_paths'?'Terminal wealth draws':'Replicate statistics'},
  ...(op==='monte_carlo_paths'?[{port:'drawdowns',type:'series',label:'Drawdown distribution'},...(advanced?[{port:'terminal_wealths',type:'series',label:'Terminal wealth distribution'}]:[])]:[]),
  {port:'sample_rows',type:'table',label:op==='monte_carlo_paths'?'Path outcomes':'Resample outcomes'},
  {port:'summary_rows',type:'table',label:'Test summary'},{port:'result',type:'json',label:'Complete result'}];
}

export function strategyNote(request){
 const op=String(request?.op||'').toLowerCase();
 if(op==='multiple_testing')return 'Include every hypothesis in the declared family. Correcting a selected subset does not correct omitted trials.';
 if(op==='monte_carlo_paths')return 'Resamples supplied net returns into empirical scenarios. It does not forecast prices or recompute trades and costs.';
 if(op==='strategy_compare')return 'Paired observations must have identical dates. The centered bootstrap p-value is approximate; supply returns after costs.';
 if(op==='block_bootstrap')return 'Block length counts ordered observations. Missing periods are not compressed; choose a block scheme appropriate for serial dependence.';
 if(op==='permutation_test'&&request.params?.design==='circular')return 'Circularly shifts one aligned series. Supply an already-lagged signal; this conditional timing test does not recompute trading costs.';
 if(op==='permutation_test'&&request.params?.design==='paired')return 'Flips paired differences under a symmetry/exchangeability null. Serial dependence requires a suitable block-based comparison instead.';
 if(op==='permutation_test')return 'Choose a randomization scheme whose exchangeability assumptions fit the data. Exact enumeration is bounded to 20,000 assignments.';
 return '';
}

export function resizeHypothesisFamily(request,action,index){
 const values=Array.isArray(request.inputs?.p_values)?[...request.inputs.p_values]:[];
 const ids=Array.isArray(request.params?.hypothesis_ids)?[...request.params.hypothesis_ids]:values.map((_,i)=>'hypothesis_'+(i+1));
 if(action==='add'){
  if(values.length>=2000)throw Error('A hypothesis family supports at most 2,000 values.');
  let next=values.length+1;while(ids.includes('hypothesis_'+next))next++;
  values.push(null);ids.push('hypothesis_'+next);
 }else if(action==='remove'){
  if(!Number.isInteger(index)||index!==values.length-1)throw Error('Remove the last hypothesis to preserve existing socket identities.');
  values.splice(index,1);ids.splice(index,1);
 }else throw Error('Choose add or remove.');
 return {inputs:{...(request.inputs||{}),p_values:values},params:{...(request.params||{}),hypothesis_ids:ids}};
}

export const STRATEGY_INTEGER_PARAMS=new Set(['n_resamples','n_paths','block_length','horizon','seed']);
export const STRATEGY_NUMERIC_PARAMS=new Set([...STRATEGY_INTEGER_PARAMS,'alpha','confidence','periods_per_year','initial_wealth','drawdown_threshold','ruin_threshold','null_value','scalar']);
const parameterLabels={n_resamples:'Monte Carlo / bootstrap draws',n_paths:'Simulated paths',block_length:'Block length (observations)',periods_per_year:'Observations per year',initial_wealth:'Initial wealth',drawdown_threshold:'Drawdown threshold (fraction)',ruin_threshold:'Ruin threshold (fraction of initial wealth)',null_value:'Null mean excess return',scalar:'Threshold when B is unwired',family_id:'Family ID',complete_family_declared:'I included the complete testing family'};
export const strategyParameterLabel=key=>parameterLabels[key]||key.replace(/_/g,' ').replace(/^\w/,letter=>letter.toUpperCase());
export function strategyParameterSpec(request,key){
 if(!isStrategyTesting(request)&&!isScalarComparison(request))return null;
 if(key==='alpha'||key==='confidence')return {min:0,max:1,step:0.01};
 if(key==='n_resamples'||key==='n_paths')return {min:1,max:20000,step:1};
 if(key==='block_length'||key==='horizon')return {min:1,max:200000,step:1};
 if(key==='seed')return {min:0,max:2147483647,step:1};
 if(key==='periods_per_year')return {min:0,max:1000000,step:'any'};
 if(key==='drawdown_threshold')return {min:0,max:1,step:0.01};
 if(key==='ruin_threshold')return {min:0,max:1,step:0.01};
 if(key==='initial_wealth')return {min:0,step:'any'};
 return null;
}
export function parseStrategyParameter(request,key,raw){
 if(raw===null||typeof raw==='boolean'||typeof raw==='string'&&!raw.trim())throw Error('Enter a finite number.');
 const value=Number(raw),spec=strategyParameterSpec(request,key);
 if(!Number.isFinite(value))throw Error('Enter a finite number.');
 if(STRATEGY_INTEGER_PARAMS.has(key)&&!Number.isSafeInteger(value))throw Error('Enter an exact whole number.');
 if(['alpha','confidence'].includes(key)&&!(value>0&&value<1))throw Error('Enter a value strictly between zero and one.');
 if(['drawdown_threshold','periods_per_year','initial_wealth'].includes(key)&&!(value>0))throw Error('Enter a positive value.');
 if(key==='ruin_threshold'&&!(value>=0&&value<1))throw Error('Enter a fraction from zero up to, but not including, one.');
 if(spec&&(value<spec.min||value>spec.max))throw Error(`Enter a value from ${spec.min} to ${spec.max}.`);
 return value;
}

export function strategyOutputKey(workflowId,stepId,blobHash){return [workflowId,stepId,blobHash].join(':');}
export async function loadStrategyTestOutput(api,{workflowId,stepId,operation}){
 if(!/^[a-f0-9]{32}$/.test(workflowId||'')||!/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(stepId||'')||!STRATEGY_TESTING_OPS.has(operation))throw Error('Select an exact retained strategy test.');
 const response=await api(`/api/workflows/${workflowId}/step-output/${encodeURIComponent(stepId)}`),payload=response?.payload;
 if(response?.step_id!==stepId||response.operation!=='stats'||response.status!=='completed'||!payload||payload.research_execution?.schema!=='quantlab2.strategy-testing-execution.v1'||payload.research_execution.operation!==operation)throw Error('The retained output does not match the selected strategy test.');
 return payload;
}
