import React,{useState} from 'react';
import {ValueEditor} from './forms.jsx';
import {isScalarComparison,isStrategyTesting,parseStrategyParameter,resizeHypothesisFamily,STRATEGY_NUMERIC_PARAMS,strategyChoices,strategyNote,strategyParameterLabel,strategyParameterSpec,strategyParamUpdate} from './strategy-testing.js';

function Parameter({request,name,value,onChange,options={},compact=false}){
 const [error,setError]=useState(''),path=['params',name],port=path.join('.'),label=strategyParameterLabel(name),choices=strategyChoices(request,name),spec=strategyParameterSpec(request,name);
 function change(next){try{onChange(['params'],strategyParamUpdate(request,name,next));setError('');}catch(error){setError(error.message);}}
 if(options.connected?.(port))return <div className="wf-field wf-connected"><span>{label}</span><strong>Connected value</strong>{options.disconnect&&<button type="button" onClick={()=>options.disconnect(port)}>Disconnect</button>}</div>;
 if(typeof value==='number'){
  function number(raw){try{change(parseStrategyParameter(request,name,raw));}catch(error){setError(error.message);}}
  return <div className={compact?'wf-w-row':'wf-field'}><label className={compact?'wf-w-head':undefined}><span className={compact?'wf-w-lbl':undefined}>{label}</span><input className={compact?'wf-w-num':undefined} aria-label={label} type="number" min={spec?.min} max={spec?.max} step={spec?.step??'any'} value={value} onChange={event=>number(event.target.value)}/></label>{compact&&Number.isFinite(spec?.min)&&Number.isFinite(spec?.max)&&name!=='seed'&&<input className="wf-w-range" aria-label={label+' slider'} type="range" min={spec.min} max={spec.max} step={spec.step} value={value} onChange={event=>number(event.target.value)}/>} {error&&<small className="wf-error" role="alert">{error}</small>}</div>;
 }
 if(choices)return <label className={compact?'wf-w-row':'wf-field'}><span className={compact?'wf-w-lbl':undefined}>{label}</span><select className={compact?'wf-w-select':undefined} aria-label={label} value={value} onChange={event=>change(event.target.value)}>{choices.map(choice=><option key={choice} value={choice}>{choice.replace(/_/g,' ')}</option>)}</select></label>;
 if(typeof value==='boolean')return <label className={compact?'wf-w-check':'wf-field wf-check'}><input aria-label={label} type="checkbox" checked={value} onChange={event=>change(event.target.checked)}/><span>{label}</span></label>;
 return <ValueEditor value={value} path={path} label={label} request={request} onChange={onChange} options={options}/>;
}

export function HypothesisFamilyFields({request,onChange,options={},compact=false}){
 const values=Array.isArray(request.inputs?.p_values)?request.inputs.p_values:[],ids=request.params?.hypothesis_ids||[],whole=options.connected?.('inputs.p_values'),last=values.length-1;
 function resize(action){const next=resizeHypothesisFamily(request,action,last);onChange(['inputs'],next.inputs);onChange(['params'],next.params);}
 return <section className={compact?'wf-w-row':'wf-guided'}>
  {whole?<p className="wf-note">P-values come from the connected array. Match one hypothesis ID to each value.</p>:<>
   {!compact&&values.map((value,index)=><fieldset key={index}><legend>Hypothesis {index+1}</legend><label className="wf-field"><span>Hypothesis ID</span><input aria-label={'Hypothesis '+(index+1)+' ID'} value={ids[index]||''} onChange={event=>{const next=[...ids];next[index]=event.target.value;onChange(['params','hypothesis_ids'],next);}}/></label><ValueEditor label={'P-value '+(index+1)} value={value} path={['inputs','p_values',index]} request={request} onChange={onChange} options={options}/></fieldset>)}
   <div className="wf-inline"><button type="button" disabled={values.length>=2000} onClick={()=>resize('add')}>Add hypothesis</button><button type="button" disabled={!values.length||options.connected?.('inputs.p_values.'+last)} onClick={()=>resize('remove')}>Remove last</button><small>{values.length} hypotheses</small></div>
  </>}
  {whole&&!compact&&<ValueEditor label="Hypothesis IDs" value={ids} path={['params','hypothesis_ids']} request={request} onChange={onChange}/>}
 </section>;
}

export function StrategyTestingFields({request,onChange,options={}}){
 const correction=request.op==='multiple_testing';
 return <section className="wf-guided"><h3>{isScalarComparison(request)?'Scalar comparison':'Strategy test controls'}</h3><p className="wf-note">{isScalarComparison(request)?'Connect two numbers, or leave B unwired to compare A with the threshold.':strategyNote(request)}</p>
  {isScalarComparison(request)&&<><ValueEditor label="Value A" value={request.a??null} path={['a']} request={request} onChange={onChange} options={options}/><ValueEditor label="Value B (optional)" value={request.b??null} path={['b']} request={request} onChange={onChange} options={options}/></>}
  {correction&&<HypothesisFamilyFields request={request} onChange={onChange} options={options}/>}
  {Object.entries(request.params||{}).filter(([key])=>!correction||key!=='hypothesis_ids').map(([key,value])=><Parameter key={key} name={key} value={value} request={request} onChange={onChange} options={options}/>)}
  {isStrategyTesting(request)&&<p className="wf-note">Hypotheses formed after viewing these results are exploratory. Use a new holdout for confirmation.</p>}
 </section>;
}

export function StrategyTestingWidgets({request,connectedPorts,onChange}){
 const options={connected:port=>connectedPorts?.has(port)};
 return <div className="wf-node-widgets nodrag nowheel" onMouseDown={event=>event.stopPropagation()}>
  {request.op==='multiple_testing'&&<HypothesisFamilyFields compact request={request} onChange={onChange} options={options}/>}
  {Object.entries(request.params||{}).filter(([key,value])=>(['number','boolean','string'].includes(typeof value)||value==null&&STRATEGY_NUMERIC_PARAMS.has(key))&&key!=='family_id'&&key!=='complete_family_declared').slice(0,5).map(([key,value])=><Parameter compact key={key} name={key} value={value} request={request} onChange={onChange} options={options}/>)}
 </div>;
}

const format=value=>value==null?'Unavailable':typeof value==='number'?Number(value.toPrecision(7)).toString():String(value);
export function StrategyTestResult({output,request,pending=false}){
 if(!output)return <p className="wf-empty">{pending?'Loading the retained strategy-test result...':'Run this node to retain a strategy-test result.'}</p>;
 const correction=request?.op==='multiple_testing',paths=request?.op==='monte_carlo_paths';
 const summary=correction?output.correction_table?.rows:output.summary_rows?.rows;
 const metrics=correction?[['rejection_count','Rejected hypotheses']]:[
  ['estimate',paths?'Median terminal wealth':'Estimate'],['p_value','P-value'],
  ['ci_lower',paths?'Scenario interval low':'CI lower'],['ci_upper',paths?'Scenario interval high':'CI upper'],
  ['drawdown_probability','Drawdown probability'],['ruin_probability','Ruin probability']];
 return <section className="wf-testing-result" aria-label="Retained strategy test result">
  {typeof output.reject_null==='boolean'&&<p role="status"><strong>{output.inference_available===false?'Inference unavailable':output.reject_null?'Null rejected':'Null not rejected'}</strong></p>}
  {output.inference_available===false&&typeof output.reject_null!=='boolean'&&<p role="status">Inference unavailable. Inspect the diagnostic details.</p>}
  <div className="wf-metric-grid">{metrics.filter(([key])=>Object.hasOwn(output,key)).map(([key,label])=><div key={key}><span>{label}</span><strong>{format(output[key])}</strong></div>)}</div>
  {Array.isArray(output.warnings)&&output.warnings.length>0&&<ul>{output.warnings.map((warning,index)=><li key={index}>{String(warning)}</li>)}</ul>}
  {Array.isArray(summary)&&summary.length>0&&<div className="wf-data-table"><table><thead><tr>{Object.keys(summary[0]).map(key=><th key={key}>{key.replace(/_/g,' ')}</th>)}</tr></thead><tbody>{summary.slice(0,100).map((row,index)=><tr key={index}>{Object.keys(summary[0]).map(key=><td key={key}>{typeof row[key]==='object'&&row[key]!==null?JSON.stringify(row[key]):format(row[key])}</td>)}</tr>)}</tbody></table>{summary.length>100&&<p className="wf-note">First 100 hypotheses shown. Connect the family table to an Interactive Table Display for the complete result.</p>}</div>}
  <details><summary>Complete retained result</summary><pre>{JSON.stringify(output,null,2)}</pre></details>
 </section>;
}
