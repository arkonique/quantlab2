import React,{useEffect,useRef,useState} from 'react';
import {studyList} from './examples.js';
import './examples.css';

export function StudyPreview({study,busy=false,onInstall}){
 const retained=study.install_mode==='bundled_retained';
 return <article className="wf-study-preview">
  <header><h3>{study.name}</h3>{retained&&<span className="wf-study-scope">Retained snapshot</span>}</header>
  <p className="wf-study-question">{study.question}</p>{study.summary&&<p>{study.summary}</p>}
  {!!study.sources?.length&&<section><h4>Sources</h4><ul className="wf-study-sources">{study.sources.map((source,index)=><li key={source.source_id||index}><strong>{source.name||source.source_id}</strong>{source.role&&<span>{source.role}</span>}{source.coverage&&<small>{source.coverage}</small>}{source.clock_note&&<small className="wf-study-clock">{source.clock_note}</small>}</li>)}</ul></section>}
  {!!study.limitations?.length&&<section><h4>Scope and clocks</h4><ul>{study.limitations.map((note,index)=><li key={index}>{note}</li>)}</ul></section>}
  {!!study.workflow_names?.length&&<section><h4>Workflows</h4><ol>{study.workflow_names.map((name,index)=><li key={index}>{name}</li>)}</ol>{study.workflow_names.length>1&&<p className="wf-note">Open companion workflows from Saved graphs. Each runs only when you choose Run.</p>}</section>}
  {!!study.requirements?.length&&<section><h4>Requirements</h4><ul>{study.requirements.map((note,index)=><li key={index}>{note}</li>)}</ul></section>}
  <footer><p className="wf-note">{retained?'Installs bundled retained data and a populated saved workflow. No provider request. ':'Installs a populated saved workflow. '}Run is a separate action. Your current draft is preserved.</p><button type="button" className="primary" disabled={busy||study.available===false} onClick={()=>onInstall(study)}>{busy?'Installing study…':'Install & open study'}</button></footer>
  {study.available===false&&<p className="wf-error">{study.reason||'This study is not available in this build.'}</p>}
 </article>;
}

export function ExamplesDialog({api,onInstall,onClose,busy=false}){
 const dialog=useRef(null),[examples,setExamples]=useState([]),[selected,setSelected]=useState(''),[loading,setLoading]=useState(true),[error,setError]=useState('');
 useEffect(()=>{const element=dialog.current,previous=document.activeElement;let current=true;element.showModal();
  api('/api/research/examples').then(value=>{if(!current)return;const items=studyList(value);setExamples(items);setSelected(items[0]?.id||'');}).catch(error=>{if(current)setError(error.message);}).finally(()=>{if(current)setLoading(false);});
  return()=>{current=false;if(element.open)element.close();if(previous?.isConnected)previous.focus({preventScroll:true});};
 },[api]);
 const study=examples.find(item=>item.id===selected);
 async function install(item){setError('');try{await onInstall(item);}catch(error){setError(error.message);}}
 return <dialog ref={dialog} className="wf-file-dialog wf-studies" aria-labelledby="wf-studies-title" onCancel={event=>{event.preventDefault();if(!busy)onClose();}}>
  <header><h2 id="wf-studies-title">Bundled studies</h2><button type="button" aria-label="Close bundled studies" disabled={busy} onClick={onClose}>×</button></header>
  {loading?<p role="status">Loading study descriptions…</p>:examples.length?<><label className="wf-field"><span>Study</span><select aria-label="Bundled study" disabled={busy} value={selected} onChange={event=>setSelected(event.target.value)}>{examples.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>{study&&<StudyPreview study={study} busy={busy} onInstall={install}/>}</>:!error&&<p>No bundled studies are available in this build.</p>}
  {error&&<p className="wf-error" role="alert">{error}</p>}
 </dialog>;
}
